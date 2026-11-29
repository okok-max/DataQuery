"""
RLS (Row-Level Security) Registry for DataQuery.

This module provides RLSToolRegistry that extends ToolRegistry with:
- SQL Injection Prevention
- Territory-Based Row-Level Security (RLS)
- Query Complexity Limits

Usage:
    from DataQuery.rls_registry import RLSToolRegistry

    registry = RLSToolRegistry()
"""

import re
import logging
from typing import Any, Dict, List, Optional, Type, TypeVar, Union

import yaml
from importlib import resources
from pathlib import Path

from DataQuery.core.registry import ToolRegistry
from DataQuery.core.agent.sql_governance import (
    SqlGovernancePolicy,
    sql_governance_rejection_reason,
    sql_semantics_rejection_reason,
    sql_skeleton_freeze_rejection_reason,
)
from DataQuery.core.tool import Tool, ToolContext, ToolRejection
from DataQuery.core.user import User
from DataQuery.capabilities.sql_runner.models import RunSqlToolArgs

logger = logging.getLogger(__name__)

T = TypeVar("T")


#带行级访问控制和 SQL 检查能力的工具注册表
class RLSToolRegistry(ToolRegistry):
    """ToolRegistry with RLS and SQL injection protection.
    
    Extends the base ToolRegistry to intercept and transform SQL queries
    before execution, applying row-level security based on user groups.
    """
    
    def __init__(
        self,
        config_path: str = "rls_config.yaml",
        audit_logger=None,  #它是审计记录器对象，负责把执行记录写到指定位置，例如 PostgreSQL。
        audit_config=None,  #它是审计行为的配置，用来控制记录方式。支持哪些选项，需要看项目中的审计配置类型
    ):
        """Initialize RLS Registry.
        
        Args:
            config_path: Path to rls_config.yaml
            audit_logger: Optional audit logger
            audit_config: Optional audit config
        """
        super().__init__(audit_logger=audit_logger, audit_config=audit_config)
        self._load_config(config_path)
        self._sql_governance_policy = SqlGovernancePolicy.from_env()
    
    #     指定路径
    #    ↓ 不存在
    # DataQuery 包资源
    #    ↓ 没找到
    # 当前 Python 文件所在目录
    #    ↓ 没找到
    # 默认配置
    def _load_config(self, config_path: str) -> None:
        """Load RLS configuration from YAML file."""
        path = Path(config_path)
        if not path.exists():
            package_resource = resources.files("DataQuery").joinpath(config_path)
            if package_resource.is_file():
                with package_resource.open("r", encoding="utf-8") as f:
                    self.config = yaml.safe_load(f)
                logger.info(f"Loaded RLS config from package resource {config_path}")
                return

            # Try relative to this file's directory as a final fallback.
            path = Path(__file__).parent / config_path

        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                self.config = yaml.safe_load(f)
            logger.info(f"Loaded RLS config from {path}")
            return

        logger.warning(f"RLS config not found at {path}, using defaults")
        self.config = self._default_config()
    
    def _default_config(self) -> Dict[str, Any]:
        """Return default RLS configuration."""
        return {
            "territory_rls": {"enabled": False, "group_territory_mapping": {}, "protected_tables": []},
            "sql_injection": {"enabled": True, "forbidden_patterns": []},  #本来应该当作普通数据的输入，被数据库当成 SQL 指令的一部分执行了。
            "sql_semantics": {
                "enabled": True,
                "check_row_grain": True,
                "check_window": True,
                "check_navigation_window": True,
                "check_aggregation": True,
                "check_rollup": True,
                "check_join": True,
                "check_partition_constant": True,
                "check_outer_join_null_filter": True,
                "require_partition_by_for_window_cues": True,
            },
            "query_limits": {"enabled": True, "max_query_length": 10000},
            "audit": {"log_sql_transformations": True, "log_rejected_queries": True},
        }
    
    # ========================================================================
    # SQL Injection Prevention
    # ========================================================================
    
    #用配置中的正则表达式检查 SQL，匹配到禁止模式时返回拒绝原因，没有匹配则返回 None
    def _detect_sql_injection(self, sql: str) -> Optional[str]:
        """Check for SQL injection patterns.
        
        Args:
            sql: SQL query string
            
        Returns:
            Rejection reason string if injection detected, None otherwise
        """
        if not self.config.get("sql_injection", {}).get("enabled", True):  #是否启用 SQL 注入检测
            return None

        allowed_metadata = self.config.get("sql_injection", {}).get(  #读取配置中“允许的数据库元数据查询模式”
            "allowed_metadata_patterns",
            [],
        )
        is_metadata_introspection = False
        for item in allowed_metadata:
            pattern = item.get("pattern", "") if isinstance(item, dict) else item
            case_sensitive = item.get("case_sensitive", True) if isinstance(item, dict) else False
            flags = 0 if case_sensitive else re.IGNORECASE
            if re.search(pattern, sql, flags):
                is_metadata_introspection = True  #判断 SQL 是否命中允许的元数据查询规则
                break
        
        forbidden = self.config.get("sql_injection", {}).get("forbidden_patterns", [])
        system_catalog_pattern = "(pg_|pg_catalog|information_schema|sys\\.)"
        
        #如果 SQL 命中了允许的元数据模式，就跳过这一条系统目录禁止规则，其他禁止规则仍继续检查。
        #逐条检查禁止规则，一旦 SQL 命中某条规则，就记录日志并返回拒绝原因。
        #         同时满足以下条件时：
        # - SQL 命中了允许的元数据查询模式。
        # - 当前禁止规则恰好是系统目录模式。
        # 就跳过当前规则，继续检查下一条。
        for item in forbidden:
            pattern = item.get("pattern", "") if isinstance(item, dict) else item
            case_sensitive = item.get("case_sensitive", True) if isinstance(item, dict) else False
            if is_metadata_introspection and pattern == system_catalog_pattern:
                continue
            
            #按照大小写选项，在 SQL 中搜索匹配内容。
            flags = 0 if case_sensitive else re.IGNORECASE
            if re.search(pattern, sql, flags):
                reason = item.get("description", "SQL injection pattern detected") if isinstance(item, dict) else "SQL injection detected"
                logger.warning(f"SQL injection blocked: {reason} - pattern: {pattern}")
                return reason
        
        return None
    
    # ========================================================================
    # Query Complexity Validation
    # ========================================================================
    
    #这个方法检查 SQL 的长度和结构数量长度 → 子查询 → CTE → JOIN。命中一项就立即返回。
    def _validate_query_complexity(self, sql: str) -> Optional[str]:
        """Validate query doesn't exceed complexity limits.
        
        Args:
            sql: SQL query string
            
        Returns:
            Rejection reason if too complex, None otherwise
        """
        if not self.config.get("query_limits", {}).get("enabled", True):
            return None
        
        limits = self.config.get("query_limits", {})
        
        # Check query length
        max_length = limits.get("max_query_length", 10000)
        if len(sql) > max_length:
            return f"Query exceeds maximum length ({len(sql)} > {max_length})"
        
        # Count subqueries
        max_subqueries = limits.get("max_subqueries", 5)
        subquery_count = len(re.findall(r"\(\s*SELECT\s", sql, re.IGNORECASE))
        if subquery_count > max_subqueries:
            return f"Query has too many subqueries ({subquery_count} > {max_subqueries})"
        
        # Count CTEs
        max_cte = limits.get("max_cte_depth", 3)
        cte_count = len(re.findall(r"\bWITH\s+", sql, re.IGNORECASE))
        if cte_count > max_cte:
            return f"Query has too many CTEs ({cte_count} > {max_cte})"
        
        # Count JOINs
        max_joins = limits.get("max_joins", 15)
        join_count = len(re.findall(r"\bJOIN\s+", sql, re.IGNORECASE))
        if join_count > max_joins:
            return f"Query has too many JOINs ({join_count} > {max_joins})"
        
        return None
    
    # ========================================================================
    # Territory-Based RLS
    # ========================================================================
    
    #根据用户所属的组，计算他可以访问哪些地区 ID。
    def _get_user_territories(self, user: User) -> List[int]:
        """Get list of territory IDs user can access.
        
        Args:
            user: User object with group_memberships
            
        Returns:
            List of allowed TerritoryIDs (empty list = no access)
        """
        mapping = self.config.get("territory_rls", {}).get("group_territory_mapping", {})
        
        allowed_territories = set()
        for group in user.group_memberships:
            territories = mapping.get(group, [])
            allowed_territories.update(territories)
        
        return list(allowed_territories)
    
    #判断当前 SQL 是否需要应用地区行级过滤
    # RLS 已开启
    # 且 SQL 以 SELECT 开头
    # 且 SQL 包含受保护表名
    def _should_apply_rls(self, sql: str) -> bool:
        """Check if RLS should be applied to this query.
        
        Args:
            sql: SQL query string
            
        Returns:
            True if RLS should be applied
        """
        if not self.config.get("territory_rls", {}).get("enabled", False):
            return False
        
        # Only apply RLS to SELECT queries
        sql_upper = sql.strip().upper()
        if not sql_upper.startswith("SELECT"):
            return False
        
        # Check if query references protected tables
        protected = self.config.get("territory_rls", {}).get("protected_tables", [])
        for table_config in protected:
            table_name = table_config.get("table", "")
            if table_name.lower() in sql.lower():
                return True
        
        return False
    
    def _extract_table_references(self, sql: str) -> List[str]:
        """Extract table references from SQL query.
        
        Args:
            sql: SQL query string
            
        Returns:
            List of table names found in FROM/JOIN clauses
        """
        tables = []
        
        # Match FROM and JOIN clauses
        pattern = r"(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_\.]*)"
        tables = re.findall(pattern, sql, re.IGNORECASE)
        
        return tables
    
    #按用户允许的地区改写 SQL
    def _apply_territory_rls(self, sql: str, user: User) -> str:
        """Apply territory-based RLS to SQL query.
        
        This method modifies the SQL to inject WHERE clauses that filter
        data based on the user's allowed territories.
        
        Args:
            sql: Original SQL query
            user: User with group memberships
            
        Returns:
            Modified SQL with RLS WHERE clauses injected
        """
        territories = self._get_user_territories(user)  #如果用户没有任何地区访问权限，就让查询返回零条记录
        
        if not territories:
            # User has no territory access - return query that returns nothing
            logger.info(f"User {user.id} has no territory access, query will return empty")
            # Find first FROM table and add WHERE 1=0 (or we could prepend LIMIT 0)
            return re.sub(
                r"(WHERE\s+.*)$",
                r"WHERE 1=0 AND \1",
                sql,
                flags=re.IGNORECASE
            )
        
        protected = self.config.get("territory_rls", {}).get("protected_tables", [])
        table_territory_map = {t.get("table", "").lower(): t for t in protected}  #读取受保护表的配置，并整理成“表名 → 配置”的字典，方便后面处理
        
        modified_sql = sql
        
        # Process each protected table
        # Process each protected table这些字段分别表示直接地区列，以及通过其他表关联地区时所需的信息。
        for table_name, table_config in table_territory_map.items():
            territory_col = table_config.get("territory_column", "")
            join_table = table_config.get("join_table", "")
            join_col = table_config.get("join_column", "")
            via_col = table_config.get("via_territory_column", "")
            
            # Check if this table is referenced in the query
            # Check if this table is referenced in the querySQL 文本中没有该表名，就跳过。
            if table_name.lower() not in modified_sql.lower():
                continue
            
            if territory_col:  #表有地区字段，才进入处理
                # Direct territory column - inject WHERE clause
                #将地区列表拼成字符串
                territory_list = ",".join(str(t) for t in territories)
                
                # Check if WHERE clause already exists
                # Check if WHERE clause already exists检查 SQL 中是否有 WHERESQL 是否已有筛选条件，以及表是否使用了别名。 目的是正确添加地区限制。
                if re.search(r"\bWHERE\b", modified_sql, re.IGNORECASE):  #已有 WHERE 时，应该用 AND 连接新条件，而不是再添加一个 WHERE
                    # Append to existing WHERE
                    # Append to existing WHERE构造表名与别名的匹配模式
                    pattern = rf"({re.escape(table_name)}\s+)(AS\s+\w+\s+)?"  #假设查询使用别名：追加地区条件时，也应使用别名
                    if re.search(pattern, modified_sql, re.IGNORECASE):
                        # Table has alias with WHERE - use comma approach
                        pass
                    
                    # Simple approach: add AND to existing WHERE for this table
                    # We need to be smarter about aliases...
                    
                    # For now, if WHERE exists and table is referenced directly,
                    # we add: AND (table.TerritoryID IN (...) OR table.TerritoryID IS NULL)
                    if f"{table_name}." in modified_sql.upper():  #如果 SQL 中有“表名.”，说明 SQL 中直接引用了该表的字段，就用表名加字段名的方式构造条件。
                        alias_match = re.search(
                            rf"{re.escape(table_name)}\s+(AS\s+)?(\w+)",  #正则查找疑似别名
                            modified_sql,
                            re.IGNORECASE
                        )
                        if alias_match:  #构造地区过滤条件——匹配到别名就用别名，没有匹配就用表名。
                            alias = alias_match.group(2)
                            new_condition = f"({alias}.{territory_col} IN ({territory_list}) OR {alias}.{territory_col} IS NULL)"
                        else:
                            new_condition = f"({table_name}.{territory_col} IN ({territory_list}) OR {table_name}.{territory_col} IS NULL)"
                        
                        # Append after WHERE
                        modified_sql = re.sub(
                            r"(WHERE\s+)(.*)$",
                            lambda m: f"{m.group(1)}{m.group(2)} AND {new_condition}",  #它追加的是 SQL 尾部，不一定是 WHERE 条件末尾
                            modified_sql,
                            flags=re.IGNORECASE | re.DOTALL
                        )
                else:  #当 SQL 没有 WHERE 时，找到受保护表的 FROM 位置，插入地区过滤条件
                    # No WHERE - add after FROM clause
                    # Find the FROM clause for this table
                    from_pattern = rf"FROM\s+{re.escape(table_name)}(?:\s+AS\s+\w+)?(?:\s*,\s*|\s+(?:LEFT|RIGHT|INNER|OUTER|CROSS)?\s*JOIN|WHERE|GROUP|ORDER|LIMIT)"
                    match = re.search(from_pattern, modified_sql, re.IGNORECASE)
                    if match:
                        insert_pos = match.end()
                        new_condition = f" WHERE {table_name}.{territory_col} IN ({territory_list}) OR {table_name}.{territory_col} IS NULL"
                        modified_sql = modified_sql[:insert_pos] + new_condition + modified_sql[insert_pos:]
        
        if modified_sql != sql and self.config.get("audit", {}).get("log_sql_transformations", True):
            logger.info(f"RLS applied for user {user.id}: territories={territories}")
        
        return modified_sql
    
    # ========================================================================
    # Main transform_args implementation
    # ========================================================================
    
    async def transform_args(  #这个方法是工具执行前的参数处理入口：检查工具参数，必要时修改参数或拒绝执行。
        self,
        tool: Tool[T],
        args: T,
        user: User,
        context: ToolContext,
    ) -> Union[T, ToolRejection]:
        """Transform and validate tool arguments based on RLS policies.
        
        This method is called by the base ToolRegistry.execute() method
        before passing arguments to the tool's execute() method.
        
        For SQL tools:
        1. Check for SQL injection patterns
        2. Validate query complexity
        3. Validate SQL shape semantics
        4. Apply territory-based RLS
        
        Args:
            tool: The tool being executed
            args: Already Pydantic-validated arguments
            user: The user executing the tool
            context: Full execution context
            
        Returns:
            Either:
            - Transformed arguments (may be unchanged)
            - ToolRejection with explanation
        """
        # Only process run_sql tool
        if tool.name not in ("run_sql", "RunSqlTool"):
            return args
        
        # Ensure args is RunSqlToolArgs
        # Ensure args is RunSqlToolArgs#确认参数是 SQL 工具参数，再取出 SQL，并保留原始文本。
        if not isinstance(args, RunSqlToolArgs):
            return args
        
        from .core.agent.intent import is_reference_request
        if is_reference_request(context.metadata or {}):
            return ToolRejection(reason="This turn asks for an explanation; SQL execution is not enabled for this turn.")

        sql = args.sql
        original_sql = sql

        # 1. SQL Injection Detection
        # 1. SQL Injection Detection#先检查 SQL 是否命中禁止模式；命中就拒绝本次工具调用
        injection_reason = self._detect_sql_injection(sql)
        if injection_reason:
            if self.config.get("audit", {}).get("log_rejected_queries", True):
                logger.warning(f"SQL injection rejected for user {user.id}: {injection_reason}")
            return ToolRejection(reason=f"SQL rejected: {injection_reason}")
        
        # 2. Query Complexity Validation
        complexity_reason = self._validate_query_complexity(sql)
        if complexity_reason:
            return ToolRejection(reason=f"Query rejected: {complexity_reason}")

        # 3. SQL Semantics Validation
        semantics_reason = sql_semantics_rejection_reason(  #检查模型提交的 SQL 是否明显偏离用户要求；发现问题就拒绝执行。
            original_sql,
            user_message=context.raw_user_message,
            context_metadata=context.metadata,
            semantics_config=self.config.get("sql_semantics", {}),
            dialect=str(context.metadata.get("dialect") or "").strip() or None,
        )
        if semantics_reason:
            if self.config.get("audit", {}).get("log_rejected_queries", True):
                logger.warning(
                    f"SQL semantics rejected for user {user.id}: {semantics_reason}"
                )
            return ToolRejection(reason=f"SQL rejected: {semantics_reason}")

        # 4. Territory-Based RLS
        if self._should_apply_rls(sql):  #需要地区过滤时，改写 SQL，再把结果写回工具参数，供后续执行。
            sql = self._apply_territory_rls(sql, user)  #将用户允许的地区作为过滤条件加入查询，返回值保存到 sql。
            
            # Log transformation if enabled
            if (
                self.config.get("audit", {}).get("log_sql_transformations", True) 
                and sql != original_sql
            ):
                logger.info(
                    f"RLS Transformation for user {user.id}: "
                    f"territories={self._get_user_territories(user)}"
                )
            
            # Update args with transformed SQL
            args.sql = sql

        governance_reason = sql_governance_rejection_reason(  #按 SQL 治理策略检查当前 SQL，不符合规则就拒绝执行。
            sql,
            context_metadata=context.metadata,
            policy=self._sql_governance_policy,
            dialect=str(context.metadata.get("dialect") or "").strip() or None,
        )
        if governance_reason:
            if self.config.get("audit", {}).get("log_rejected_queries", True):
                logger.warning(
                    f"SQL governance rejected for user {user.id}: {governance_reason}"
                )
            return ToolRejection(reason=f"SQL rejected: {governance_reason}")

        freeze_reason = sql_skeleton_freeze_rejection_reason(  #检查当前 SQL 是否违反已经冻结的查询结构，违反就拒绝执行。
            sql,
            context_metadata=context.metadata,
            dialect=str(context.metadata.get("dialect") or "").strip() or None,
        )
        if freeze_reason:
            if self.config.get("audit", {}).get("log_rejected_queries", True):
                logger.warning(
                    f"SQL frozen skeleton rejected for user {user.id}: {freeze_reason}"
                )
            return ToolRejection(reason=f"SQL rejected: {freeze_reason}")

        return args


# ========================================================================
# Convenience function for creating RLS-enabled registry
# ========================================================================

def create_rls_registry(
    config_path: str = "rls_config.yaml",
    audit_logger=None,
) -> RLSToolRegistry:
    """Create an RLS-enabled ToolRegistry.
    
    Args:
        config_path: Path to rls_config.yaml
        audit_logger: Optional audit logger
        
    Returns:
        Configured RLSToolRegistry instance
    """
    return RLSToolRegistry(
        config_path=config_path,
        audit_logger=audit_logger,
    )
