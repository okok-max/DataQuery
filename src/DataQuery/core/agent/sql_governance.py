from __future__ import annotations
"""
Shared SQL-governance state machine and compatibility facade.

The pure shape/profile/rejection logic and prompt rendering live in helper
modules so this module can focus on state tracking, freeze decisions, and
request metadata assembly.
"""

import asyncio
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .sql_governance_prompt import (
    DEFAULT_SQL_GOVERNANCE_PROMPT,
    DEFAULT_SQL_GOVERNANCE_RECAP,
    build_sql_governance_prompt_block,
    build_sql_governance_recap_block,
)
from .sql_governance_shape import (
    SqlGovernanceProfile,
    _collapse_sql,
    _dedupe_preserve_order,
    _normalize_text,
    _profile_category_hints,
    _profile_gap_categories,
    _resolve_sql_family_state,
    _sql_repair_strategy_from_snapshot,
    _safe_bool,
    _safe_float,
    _safe_int,
    _shape_family_signature,
    _shape_signature_from_features,
    analyze_sql_shape,
    analyze_sql_text,
    build_sql_governance_profile,
    infer_profile_from_message,
    parse_sql_governance_profile,
    sql_governance_rejection_reason,
    sql_semantics_rejection_reason,
    sql_skeleton_freeze_rejection_reason,
)

logger = logging.getLogger(__name__)

@dataclass(slots=True)
class SqlGovernancePolicy:
    """Policy knobs for SQL strategy governance."""

    max_query_length: int = 10000
    max_subqueries: int = 5#子查询数量上限
    max_cte_depth: int = 3#当前实现中检查的是 CTE 数量上限
    max_joins: int = 15
    recap_trigger_ratio: float = 0.7#配置按工具循环进度触发提醒的比例和最低次数。
    recap_min_tool_iterations: int = 4
    freeze_trigger_ratio: float = 0.65#方案冻结的配置
    freeze_min_tool_iterations: int = 8
    freeze_min_best_sql_support: int = 2#最佳候选 SQL 至少需要获得两次支持，才能满足“已验证方案”的支持次数要求。
    system_prompt_block: str = DEFAULT_SQL_GOVERNANCE_PROMPT
    recap_message: str = DEFAULT_SQL_GOVERNANCE_RECAP

    @classmethod
    def from_env(cls, prefix: str = "SQL_GOVERNANCE_") -> "SqlGovernancePolicy":
        """Build a policy from environment variables."""
        return cls(
            max_query_length=_safe_int(os.getenv(f"{prefix}MAX_QUERY_LENGTH"), 10000),
            max_subqueries=_safe_int(os.getenv(f"{prefix}MAX_SUBQUERIES"), 5),
            max_cte_depth=_safe_int(os.getenv(f"{prefix}MAX_CTE_DEPTH"), 3),
            max_joins=_safe_int(os.getenv(f"{prefix}MAX_JOINS"), 15),
            recap_trigger_ratio=_safe_float(
                os.getenv(f"{prefix}RECAP_TRIGGER_RATIO"), 0.7
            ),
            recap_min_tool_iterations=_safe_int(
                os.getenv(f"{prefix}RECAP_MIN_TOOL_ITERATIONS"), 4
            ),
            freeze_trigger_ratio=_safe_float(
                os.getenv(f"{prefix}FREEZE_TRIGGER_RATIO"), 0.65
            ),
            freeze_min_tool_iterations=_safe_int(
                os.getenv(f"{prefix}FREEZE_MIN_TOOL_ITERATIONS"), 8
            ),
            freeze_min_best_sql_support=_safe_int(
                os.getenv(f"{prefix}FREEZE_MIN_BEST_SQL_SUPPORT"), 2
            ),
        )


@dataclass(slots=True)
class SqlGovernanceState:#保存 SQL 治理的运行状态
    """Conversation-scoped SQL governance state."""

    conversation_id: str
    profile: Optional[SqlGovernanceProfile] = None#当前查询任务的特征，例如需要排名、聚合、连接
    profile_signature: Optional[str] = None
    last_user_message: Optional[str] = None
    last_request_id: Optional[str] = None
    last_recap_request_id: Optional[str] = None#最近触发目标提醒的请求 ID
    sql_attempts: int = 0#SQL 查询尝试次数
    sql_successes: int = 0
    sql_failures: int = 0
    metadata_query_failures: int = 0#元数据查询失败次数
    last_sql_result_success: Optional[bool] = None#最近一次 SQL 查询结果是否成功
    last_sql_result_has_metadata_query: bool = False#最近一次 SQL 查询是否包含元数据查询
    last_sql_text: Optional[str] =  None#最近一次 SQL 查询文本
    last_sql_signature: Optional[str] = None#最近一次 SQL 查询签名
    last_sql_core_signature: Optional[str] = None#最近一次 SQL 查询核心签名
    last_sql_canonical_signature: Optional[str] = None#最近一次 SQL 查询规范签名
    last_success_sql_canonical_signature: Optional[str] = None#最近一次成功的 SQL 查询规范签名
    last_sql_features: Dict[str, Any] = field(default_factory=dict)#最近一次 SQL 查询的特征
    last_gap_categories: List[str] = field(default_factory=list)#最近一次查询的间隙类别
    last_tool_iterations: Optional[int] = None#最近一次查询的工具迭代次数
    last_max_tool_iterations: Optional[int] = None#最近一次查询的最大工具迭代次数
    last_result_metadata: Dict[str, Any] = field(default_factory=dict)
    last_rejection_reason: Optional[str] = None#最近一次拒绝的原因
    last_rejection_reason_count: int = 0#最近一次拒绝的原因计数
    same_success_sql_canonical_streak: int = 0#连续成功的 SQL 查询规范签名 streak
    turn_local_repair_mode: bool = False#是否开启本地修复模式
    sql_family: Optional[str] = None#SQL 家族
    sql_family_candidates: List[str] = field(default_factory=list)#SQL 家族候选列表
    row_grain_state: Dict[str, Any] = field(default_factory=dict)#行粒度状态 就是查询结果中的“一行代表什么
    best_sql_text: Optional[str] = None
    best_sql_shape: Dict[str, Any] = field(default_factory=dict)
    best_sql_signature: Optional[str] = None
    best_sql_core_signature: Optional[str] = None
    best_sql_canonical_signature: Optional[str] = None
    best_sql_gap_categories: List[str] = field(default_factory=list)
    best_sql_support_count: int = 0
    sql_exploration_frozen: bool = False
    frozen_sql_text: Optional[str] = None
    frozen_sql_shape: Dict[str, Any] = field(default_factory=dict)
    frozen_sql_signature: Optional[str] = None
    frozen_sql_core_signature: Optional[str] = None
    frozen_sql_canonical_signature: Optional[str] = None
    freeze_reason: Optional[str] = None
    freeze_trigger_tool_iterations: Optional[int] = None
    freeze_trigger_max_tool_iterations: Optional[int] = None
    last_freeze_evaluation: Dict[str, Any] = field(default_factory=dict)


def _profile_has_signal(profile: Optional[SqlGovernanceProfile]) -> bool:#任务配置有没有可用信息
    if profile is None:
        return False
    return bool(profile.categories or profile.notes or profile.allow_metadata_query)


def _sql_rejection_reason_text(result_metadata: Dict[str, Any]) -> str:#从元数据中提取原因文字
    for key in ("error", "reason", "result_for_llm", "content"):
        value = result_metadata.get(key)
        if isinstance(value, str) and value.strip():
            return _normalize_text(value)
    return ""


def _sql_turn_local_repair_mode(state: "SqlGovernanceState", *, policy: Optional["SqlGovernancePolicy"] = None) -> bool:
    anchor_tier = _sql_anchor_tier_from_state(state, policy=policy)#是否应该围绕已有方案局部修改
    if anchor_tier not in {"candidate", "validated"}:#只有存在候选方案或已验证方案，才继续判断。没有可参考的方案，就不进入局部修复
        return False
    if state.sql_exploration_frozen:#已经冻结方案时，这个函数不再启用局部修复模式，交给冻结后的处理机制
        return False

    row_grain_status = str(state.row_grain_state.get("status") or "").strip().lower()
    if row_grain_status != "aligned":
        return False

    if state.same_success_sql_canonical_streak >= 2:#前提满足后，检查两个触发条件 重复成功使用相同规范化 SQL 结构的计数达到 2，说明已有可沿用的结构。
        return True
    if state.last_rejection_reason_count >= 2:#相同拒绝原因重复出现至少 2 次，说明需要针对这个问题修复。
        return True
    return False


def _runtime_profile_categories_from_snapshot(
    data: Dict[str, Any],
) -> List[str]:
    categories: List[str] = []
    sql_family = str(data.get("sql_family") or "").strip().lower()
    row_grain_state = data.get("row_grain_state")
    if not isinstance(row_grain_state, dict):
        row_grain_state = {}

    expected_row_grain = str(row_grain_state.get("expected") or "").strip().lower()
    observed_row_grain = str(row_grain_state.get("observed") or "").strip().lower()
    row_status = str(row_grain_state.get("status") or "").strip().lower()

    if sql_family in {"navigation", "ranking"}:
        categories.append("window")
    if sql_family == "ranking":
        categories.append("ranking")
    if sql_family == "rollup":
        categories.extend(["rollup", "grouping"])
    if sql_family in {"aggregation", "grouping"}:
        categories.extend(["aggregation", "grouping"])
    if sql_family == "join":
        categories.append("join")
    if sql_family == "subquery":
        categories.append("subquery")
    if sql_family == "ordering":
        categories.append("ordering")
    if sql_family == "filtering":
        categories.append("filtering")
    if sql_family == "detail":
        categories.append("detail")

    if expected_row_grain == "subtotal" or observed_row_grain == "subtotal":
        categories.extend(["rollup", "grouping"])
    elif expected_row_grain == "grouped" or observed_row_grain in {"grouped", "summary"}:
        categories.extend(["aggregation", "grouping"])
    elif row_status and not categories:
        categories.append("detail")
    elif row_status == "aligned" and sql_family in {"navigation", "ranking"}:
        categories.append("window")

    return _dedupe_preserve_order(categories)


def _profile_from_runtime_profile_snapshot(
    data: Any,
) -> Optional[SqlGovernanceProfile]:
    if not isinstance(data, dict):
        return None

    categories = _runtime_profile_categories_from_snapshot(data)
    notes = []
    anchor_tier = str(data.get("anchor_tier") or "").strip().lower()
    freeze_reason = str(data.get("freeze_reason") or "").strip()
    row_grain_state = data.get("row_grain_state")
    if anchor_tier:
        notes.append(f"anchor_tier={anchor_tier}")
    if freeze_reason:
        notes.append(f"freeze_reason={freeze_reason}")
    if isinstance(row_grain_state, dict):
        row_status = str(row_grain_state.get("status") or "").strip().lower()
        if row_status:
            notes.append(f"row_grain={row_status}")

    if not (categories or notes):
        return None

    return SqlGovernanceProfile(
        source="runtime",
        categories=categories,
        notes=_dedupe_preserve_order(notes),
    )


def _is_metadata_shape(features: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(features, dict):
        return False
    return bool(features.get("metadata_query"))


def _build_runtime_profile_snapshot(#整理参考方案的快照
    state: "SqlGovernanceState",
    *,
    policy: Optional["SqlGovernancePolicy"] = None,
) -> Dict[str, Any]:
    anchor_tier = _sql_anchor_tier_from_state(state, policy=policy)
    anchor_text = state.frozen_sql_text or state.best_sql_text
    anchor_shape = dict(state.frozen_sql_shape or state.best_sql_shape)#优先使用冻结方案；对应内容为空时，回退到最佳候选
    if (
        anchor_tier is None
        or not anchor_text
        or not anchor_shape
        or _is_metadata_shape(anchor_shape)
    ):
        return {}

    anchor_preview = _sql_anchor_preview_from_state(state)#生成一段简短的 SQL 预览，然后返回：

    return {
        "source": "runtime",#信息来自运行过程中积累的状态
        "anchor_tier": anchor_tier,
        "sql_family": _sql_anchor_family_from_state(state),#参考方案的策略类别
        "row_grain_state": dict(state.row_grain_state),
        "freeze_reason": state.freeze_reason,
        "best_sql_preview": anchor_preview,#sql预览
    }


def _sql_active_shape_from_state(state: "SqlGovernanceState") -> Dict[str, Any]:#选择当前分析的结构
    return dict(
        state.last_sql_features
        or state.frozen_sql_shape
        or state.best_sql_shape
        or {}
    )


def _sql_repair_strategy_snapshot(#准备修复策略
    state: "SqlGovernanceState",
) -> Dict[str, Any]:
    active_shape = _sql_active_shape_from_state(state)
    sql_family = str(
        state.sql_family
        or active_shape.get("sql_family")
        or _shape_family_signature(active_shape)
        or ""
    ).strip().lower()
    return _sql_repair_strategy_from_snapshot(#根据 SQL 的结构和任务缺失项，选择修复方式——局部修复，或者结构重写。
        sql_family=sql_family,
        features=active_shape,
        row_grain_state=state.row_grain_state,
        gap_categories=state.last_gap_categories,
    )


def _sql_anchor_tier_from_state(#判断当前作为参考的 SQL 方案处于哪个等级。
    state: "SqlGovernanceState",
    *,
    policy: Optional["SqlGovernancePolicy"] = None,
) -> Optional[str]:
    if state.sql_exploration_frozen and state.frozen_sql_text and state.frozen_sql_shape:#优先检查是否有已冻结的方案
        if not _is_metadata_shape(state.frozen_sql_shape):
            return "frozen"

    if not state.best_sql_text or not state.best_sql_shape:#检查最佳候选是否存在
        return None
    if _is_metadata_shape(state.best_sql_shape):
        return None

    effective_policy = policy or SqlGovernancePolicy.from_env()#确定支持次数的最低要求
    min_support = max(2, effective_policy.freeze_min_best_sql_support)#传入策略就使用它；没有传入就从环境变量创建。
    row_grain_status = str(state.row_grain_state.get("status") or "").strip().lower()#获取行粒度状态

    if (
        state.best_sql_support_count >= min_support#候选 SQL 的支持次数足够。
        and row_grain_status == "aligned"#行粒度状态是对齐的。
        and not state.best_sql_gap_categories#      候选 SQL 没有间隙类别。没有记录到的任务要求缺失项。
    ):
        return "validated"#已验证”指通过当前治理规则，不等于已经证明 SQL 的业务答案完全正确。

    return "candidate"#有候选但条件不足，返回候选等级


def _sql_anchor_preview_from_state(state: "SqlGovernanceState") -> str:#把参考 SQL 整理成一行、最多 160 个字符的预览文字
    anchor_text = state.frozen_sql_text or state.best_sql_text
    if not anchor_text:
        return ""
    preview = _collapse_sql(anchor_text)
    if len(preview) > 160:
        preview = f"{preview[:157]}..."
    return preview


def _sql_anchor_family_from_state(state: "SqlGovernanceState") -> Optional[str]:#获取参考 SQL 的策略类别，例如聚合、排名、表连接或明细查询
    anchor_shape = state.frozen_sql_shape or state.best_sql_shape#“参考 SQL 的结构特征字典”。
#     {
#     "table_references": ["orders"],
#     "has_aggregation": True,
#     "has_group_by": True,
#     "has_join": False,
# }
    if isinstance(anchor_shape, dict) and anchor_shape:
        family = _shape_family_signature(anchor_shape)#根据结构推断类别
        if family:
            return family
    if state.sql_exploration_frozen and state.sql_family:
        return state.sql_family
    return state.sql_family


def _sql_should_emit_recap(#判断当前 SQL 查询过程是否需要给 LLM 添加目标提醒，帮助它纠正偏离或停止无效尝试
    state: "SqlGovernanceState",
    *,
    policy: Optional["SqlGovernancePolicy"] = None,
) -> bool:
    anchor_tier = _sql_anchor_tier_from_state(state, policy=policy)
    if state.sql_exploration_frozen:
        return False

    row_grain_status = str(state.row_grain_state.get("status") or "").strip().lower()
    anchor_family = str(_sql_anchor_family_from_state(state) or "").strip().lower()
    current_family = str(state.sql_family or "").strip().lower()
    has_drift = (#判断是否出现偏离信号
        state.last_sql_result_success is False#最近 SQL 执行失败
        or state.last_sql_result_has_metadata_query#最近 SQL 执行结果包含元数据查询
        or row_grain_status == "mismatch"#最近 SQL 执行结果的行粒度状态不匹配
        or bool(state.last_gap_categories)#最近 SQL 执行结果的间隙类别不为空
        or (anchor_family and current_family and anchor_family != current_family)#最近 SQL 执行结果的策略类别与参考方案不一致
    )

    if state.last_sql_result_success is False and (#最近执行失败时，提醒
        has_drift
        or state.last_rejection_reason_count > 0
        or state.sql_attempts >= 1
    ):
        return True

    if anchor_tier in {"candidate", "validated"}:#有参考方案时，检查偏离或局部修复模式
        if has_drift or state.turn_local_repair_mode:
            return True
        return False

    if state.last_rejection_reason_count >= 2:#没有进入上述分支时，再检查重复拒绝
        return True

    return False


@dataclass(slots=True)
class SqlGovernanceStack:
    """Convenience wrapper for the hook/middleware bundle."""

    policy: SqlGovernancePolicy
    manager: "SqlGovernanceManager"
    hook: Any
    middleware: Any


class SqlGovernanceManager:#这个 Manager 负责管理各个会话的 SQL 治理状态
    """Track SQL strategy state for one or more conversations."""

    def __init__(self, policy: Optional[SqlGovernancePolicy] = None) -> None:
        self.policy = policy or SqlGovernancePolicy.from_env()
        self._states: Dict[str, SqlGovernanceState] = {}
        self._lock = asyncio.Lock()

    async def get_state(self, conversation_id: str) -> SqlGovernanceState:#初始化和获取状态
        if not conversation_id:
            conversation_id = "unknown"

        async with self._lock:
            state = self._states.get(conversation_id)
            if state is None:
                state = SqlGovernanceState(conversation_id=conversation_id)
                self._states[conversation_id] = state
            return state

    async def register_request_profile(#接收本次任务信息
        self,
        *,
        conversation_id: str,
        request_id: Optional[str],
        profile: Optional[SqlGovernanceProfile],#已经整理好的任务特征
        user_message: Optional[str] = None,
    ) -> SqlGovernanceState:
        state = await self.get_state(conversation_id)
        async with self._lock:
            current = self._states[state.conversation_id]
            current.last_request_id = request_id
            profile = profile if _profile_has_signal(profile) else None
            current.profile = profile
            current.profile_signature = profile.signature() if profile else None
            if user_message is not None:
                current.last_user_message = user_message

            strategy_snapshot = _resolve_sql_family_state(#综合信息判断查询策略和粒度 具体如何选择类别、判断粒度
                profile=current.profile,
                features=current.last_sql_features,
                last_gap_categories=current.last_gap_categories,
                user_message=current.last_user_message,
                current_family=current.sql_family,
            )
            current.sql_family = strategy_snapshot["sql_family"]
            current.sql_family_candidates = list(
                strategy_snapshot["sql_family_candidates"]
            )
            current.row_grain_state = dict(strategy_snapshot["row_grain_state"])
            return current

    async def observe_sql_result(#每次 SQL 工具返回结果后，记录执行情况，分析 SQL，更新最佳候选，再判断是否应该固定查询方案。
        self,
        *,
        conversation_id: str,
        request_id: Optional[str],
        result_metadata: Dict[str, Any],
        success: bool,
    ) -> SqlGovernanceState:
#         记录结果和次数
#                ↓
    # 分析 SQL 结构、签名和缺失项
    #       ↓
    # 更新重复成功或重复错误记录
    #       ↓
    # 更新策略类别与结果粒度
    #       ↓
    # 维护最佳候选 SQL
    #       ↓
    # 判断修复方式和是否冻结
        state = await self.get_state(conversation_id)
        async with self._lock:
            current = self._states[state.conversation_id]
            current.last_result_metadata = dict(result_metadata or {})
            current.last_sql_result_success = success#保存本次结果，更新执行次数
            current.sql_attempts += 1
            if success:
                current.sql_successes += 1
            else:
                current.sql_failures += 1

            sql_text = (
                current.last_result_metadata.get("executed_sql")#获取 SQL 文本和循环次数
                or current.last_result_metadata.get("sql")
                or current.last_sql_text
            )
            current.last_tool_iterations = _safe_int(
                current.last_result_metadata.get("tool_iterations"), 0
            )
            current.last_max_tool_iterations = _safe_int(
                current.last_result_metadata.get("max_tool_iterations"), 0
            )
            if isinstance(sql_text, str) and sql_text.strip():#分析 SQL 的结构
                current.last_sql_text = sql_text.strip()
                sql_dialect = current.last_result_metadata.get("dialect")
                if sql_dialect is not None:
                    sql_dialect = str(sql_dialect).strip() or None
                current.last_sql_features = analyze_sql_text(#根据 SQL 及数据库方言，提取表引用、JOIN、分组、聚合等结构特征。
                    current.last_sql_text,
                    dialect=sql_dialect,
                )
                current.last_sql_signature = _shape_signature_from_features(#然后生成三种签名
                    current.last_sql_features,
                    core=False,
                )
                current.last_sql_core_signature = _shape_signature_from_features(
                    current.last_sql_features,
                    core=True,
                )
                current.last_sql_canonical_signature = _shape_signature_from_features(
                    current.last_sql_features,
                    core=True,
                    canonical=True,
                )
                current.last_sql_result_has_metadata_query = bool(#接着判断是不是元数据查询，并对比任务要求：
                    current.last_sql_features.get("metadata_query")
                )
                if current.last_sql_result_has_metadata_query:
                    current.metadata_query_failures += 1
                current.last_gap_categories = _profile_gap_categories(#得到当前缺失的类别
                    current.profile,
                    current.last_sql_features,
                )
            else:
                current.last_sql_result_has_metadata_query = False
                current.last_gap_categories = []
                current.last_sql_signature = None
                current.last_sql_core_signature = None
                current.last_sql_canonical_signature = None#如果没有有效文本，则清空本次签名和缺失项等字段。这个分支没有清空此前的 last_sql_features。

            rejection_reason = _sql_rejection_reason_text(current.last_result_metadata)#更新成功重复记录或错误记录
            if success:
                if (
                    current.last_sql_canonical_signature#如果是具有规范化签名的业务 SQL：
                    and not current.last_sql_result_has_metadata_query
                ):
                    if (
                        current.last_success_sql_canonical_signature
                        == current.last_sql_canonical_signature
                    ):
                        current.same_success_sql_canonical_streak = max(#与上一次成功的签名相同：重复成功计数增加。
                            1, current.same_success_sql_canonical_streak + 1
                        )
                    else:
                        current.same_success_sql_canonical_streak = 1#不同：计数重新设为
                    current.last_success_sql_canonical_signature = (#保存最新成功签名
                        current.last_sql_canonical_signature
                    )
                else:
                    current.same_success_sql_canonical_streak = 0
                    current.last_success_sql_canonical_signature = None
                current.last_rejection_reason = None#同时清空拒绝原因：
                current.last_rejection_reason_count = 0
            else:
                if rejection_reason:
                    if rejection_reason == current.last_rejection_reason:#原因与上次相同：重复原因次数增加
                        current.last_rejection_reason_count += 1
                    else:
                        current.last_rejection_reason = rejection_reason
                        current.last_rejection_reason_count = 1#原因不同：保存新原因，计数设为1
                else:
                    current.last_rejection_reason = None#没有原因：清空原因记录。
                    current.last_rejection_reason_count = 0

            strategy_snapshot = _resolve_sql_family_state(#结合任务配置、最新 SQL 结构、缺失项、用户问题和已有类别，重新判断：
                profile=current.profile,
                features=current.last_sql_features,
                last_gap_categories=current.last_gap_categories,
                user_message=current.last_user_message,
                current_family=current.sql_family,
            )
            current.sql_family = strategy_snapshot["sql_family"]
            current.sql_family_candidates = list(
                strategy_snapshot["sql_family_candidates"]
            )
            current.row_grain_state = dict(strategy_snapshot["row_grain_state"])

            if (
                success
                and current.last_sql_text
                and current.last_sql_core_signature
                and not current.last_sql_result_has_metadata_query
                and not current.sql_exploration_frozen
            ):
                current_gap_count = len(current.last_gap_categories)
                best_gap_count = len(current.best_sql_gap_categories)
                current_core_signature = current.last_sql_core_signature
                current_canonical_signature = (
                    current.last_sql_canonical_signature or current_core_signature
                )
                current_full_signature = current.last_sql_signature

                if not current.best_sql_canonical_signature:
                    current.best_sql_text = current.last_sql_text
                    current.best_sql_shape = dict(current.last_sql_features)
                    current.best_sql_signature = current_full_signature
                    current.best_sql_core_signature = current_core_signature
                    current.best_sql_canonical_signature = current_canonical_signature
                    current.best_sql_gap_categories = list(current.last_gap_categories)
                    current.best_sql_support_count = 1
                elif (
                    current_canonical_signature
                    == current.best_sql_canonical_signature
                    and current_gap_count <= best_gap_count
                ):
                    current.best_sql_text = current.last_sql_text
                    current.best_sql_shape = dict(current.last_sql_features)
                    current.best_sql_signature = current_full_signature
                    current.best_sql_core_signature = current_core_signature
                    current.best_sql_canonical_signature = current_canonical_signature
                    current.best_sql_gap_categories = list(current.last_gap_categories)
                    current.best_sql_support_count += 1
                elif current_gap_count < best_gap_count:
                    current.best_sql_text = current.last_sql_text
                    current.best_sql_shape = dict(current.last_sql_features)
                    current.best_sql_signature = current_full_signature
                    current.best_sql_core_signature = current_core_signature
                    current.best_sql_canonical_signature = current_canonical_signature
                    current.best_sql_gap_categories = list(current.last_gap_categories)
                    current.best_sql_support_count = 1

            current.turn_local_repair_mode = _sql_turn_local_repair_mode(#根据已有候选、粒度、重复成功或拒绝情况，判断是否适合局部修复。
                current,
                policy=self.policy,
            )
            repair_snapshot = _sql_repair_strategy_snapshot(current)#得到修复策略。如果建议结构重写：
            if repair_snapshot.get("repair_strategy") == "structural_rewrite":
                current.turn_local_repair_mode = False
            #判断是否冻结方案
            freeze_threshold = max(#先计算循环阈值：
                self.policy.freeze_min_tool_iterations,
                int(current.last_max_tool_iterations * self.policy.freeze_trigger_ratio)
                if current.last_max_tool_iterations and current.last_max_tool_iterations > 0
                else self.policy.freeze_min_tool_iterations,
            )
            freeze_reason_detail: Optional[str] = None
            should_freeze = False
            anchor_tier = _sql_anchor_tier_from_state(current, policy=self.policy)
            profile_state = (
                "present" if _profile_has_signal(current.profile) else "missing"
            )#不满足的情况
            if current.sql_exploration_frozen:
                freeze_reason_detail = "already_frozen"
            elif current.best_sql_canonical_signature is None:
                freeze_reason_detail = "no_valid_skeleton"
            elif anchor_tier != "validated":
                freeze_reason_detail = f"anchor_not_validated:{anchor_tier or 'missing'}"
            elif current.last_tool_iterations is None:
                freeze_reason_detail = "missing_tool_iterations"
            elif current.last_tool_iterations < freeze_threshold:
                freeze_reason_detail = (
                    f"below_threshold:{current.last_tool_iterations}/{freeze_threshold}"
                )
            else:
                should_freeze = True
                freeze_reason_detail = "freeze"
            #然后把决策、原因、候选支持次数、签名和修复策略等保存到：
            current.last_freeze_evaluation = {
                "decision": "frozen" if should_freeze else "not_frozen",
                "reason": freeze_reason_detail,
                "profile_state": profile_state,
                "tool_iterations": current.last_tool_iterations,
                "max_tool_iterations": current.last_max_tool_iterations,
                "threshold": freeze_threshold,
                "anchor_tier": anchor_tier,
                "best_sql_support_count": current.best_sql_support_count,
                "best_sql_gap_categories": list(current.best_sql_gap_categories),
                "best_sql_core_signature": current.best_sql_core_signature,
                "best_sql_canonical_signature": current.best_sql_canonical_signature,
                "current_sql_core_signature": current.last_sql_core_signature,
                "current_sql_canonical_signature": current.last_sql_canonical_signature,
                "same_success_sql_canonical_streak": current.same_success_sql_canonical_streak,
                "last_rejection_reason": current.last_rejection_reason,
                "last_rejection_reason_count": current.last_rejection_reason_count,
                "turn_local_repair_mode": current.turn_local_repair_mode,
                "repair_strategy": repair_snapshot.get("repair_strategy"),
                "repair_reason": repair_snapshot.get("repair_reason"),
            }

            if current.last_tool_iterations is not None and current.last_tool_iterations >= freeze_threshold:
                logger.info(
                    "SQL freeze evaluation: conversation_id=%s decision=%s reason=%s "
                    "tool_iterations=%s threshold=%s best_support=%s best_gap_count=%s "
                    "anchor_tier=%s best_canonical=%s current_canonical=%s",
                    current.conversation_id,
                    current.last_freeze_evaluation["decision"],
                    current.last_freeze_evaluation["reason"],
                    current.last_tool_iterations,
                    freeze_threshold,
                    current.best_sql_support_count,
                    len(current.best_sql_gap_categories),
                    anchor_tier,
                    current.best_sql_canonical_signature,
                    current.last_sql_canonical_signature,
                )

            should_freeze = (
                should_freeze
                and not current.sql_exploration_frozen
            )#真正保存冻结方案
            if should_freeze:
                current.sql_exploration_frozen = True
                current.frozen_sql_text = current.best_sql_text
                current.frozen_sql_shape = dict(current.best_sql_shape)
                current.frozen_sql_signature = current.best_sql_signature
                current.frozen_sql_core_signature = current.best_sql_core_signature
                current.frozen_sql_canonical_signature = (
                    current.best_sql_canonical_signature
                )
                current.freeze_reason = (
                    "Validated SQL skeleton frozen at "
                    f"{current.last_tool_iterations}/{current.last_max_tool_iterations or 'unknown'} "
                    "tool iterations"
                )
                current.freeze_trigger_tool_iterations = current.last_tool_iterations
                current.freeze_trigger_max_tool_iterations = current.last_max_tool_iterations
                logger.info(
                    "SQL skeleton frozen: conversation_id=%s tool_iterations=%s "
                    "threshold=%s support=%s freeze_reason=%s canonical_signature=%s",
                    current.conversation_id,
                    current.last_tool_iterations,
                    freeze_threshold,
                    current.best_sql_support_count,
                    current.freeze_reason,
                    current.frozen_sql_canonical_signature,
                )
                #最终返回更新后的原始状态对象，供后续请求、提醒和 SQL 检查使用。
            current.last_request_id = request_id or current.last_request_id
            return current

    async def build_request_metadata(#把当前会话的 SQL 治理状态打包成字典，供后续请求和治理逻辑使用。
        self,
        *,
        conversation_id: str,
    ) -> Dict[str, Any]:
        """Return a compact snapshot suitable for request.metadata."""
        state = await self.get_state(conversation_id)
        async with self._lock:
            current = self._states[state.conversation_id]
            if (
                current.sql_attempts == 0
                and current.last_sql_text is None
                and not current.last_gap_categories
                and not current.sql_family
                and not current.row_grain_state
                and not current.best_sql_text
                and not current.frozen_sql_text
            ):
                return {}

            last_sql_shape = dict(current.last_sql_features)#准备结构、参考方案和修复策略
            runtime_profile = _build_runtime_profile_snapshot(current)
            repair_snapshot = _sql_repair_strategy_snapshot(current)
            feature_names = _dedupe_preserve_order(
                current.last_sql_features.get("feature_names") or []
            )
            summary_text = ""#生成最近 SQL 的可读摘要
            if current.last_sql_text:
                sql_preview = current.last_sql_text.strip()
                if len(sql_preview) > 180:
                    sql_preview = f"{sql_preview[:177]}..."
                outcome = "success" if current.last_sql_result_success else "failure"
                feature_preview = ", ".join(feature_names[:4]) if feature_names else ""
                if feature_preview:
                    summary_text = (
                        f"run_sql[{outcome}] features={feature_preview} sql='{sql_preview}'"
                    )
                else:
                    summary_text = f"run_sql[{outcome}] sql='{sql_preview}'"

            return {
                "sql_governance": {
                    "conversation_id": current.conversation_id,
                    "sql_attempts": current.sql_attempts,
                    "sql_successes": current.sql_successes,
                    "sql_failures": current.sql_failures,
                    "metadata_query_failures": current.metadata_query_failures,
                    "last_sql_result_success": current.last_sql_result_success,
                    "last_sql_result_has_metadata_query": current.last_sql_result_has_metadata_query,
                    "last_sql_text": current.last_sql_text,
                    "last_sql_signature": current.last_sql_signature,
                    "last_sql_core_signature": current.last_sql_core_signature,
                    "last_sql_canonical_signature": current.last_sql_canonical_signature,
                    "last_success_sql_canonical_signature": current.last_success_sql_canonical_signature,
                    "last_sql_shape": last_sql_shape,
                    "last_gap_categories": list(current.last_gap_categories),
                    "last_tool_iterations": current.last_tool_iterations,
                    "last_max_tool_iterations": current.last_max_tool_iterations,
                    "same_success_sql_canonical_streak": current.same_success_sql_canonical_streak,
                    "last_rejection_reason": current.last_rejection_reason,
                    "last_rejection_reason_count": current.last_rejection_reason_count,
                    "turn_local_repair_mode": current.turn_local_repair_mode,
                    "repair_strategy": repair_snapshot.get("repair_strategy"),
                    "repair_reason": repair_snapshot.get("repair_reason"),
                    "repair_signals": list(repair_snapshot.get("repair_signals") or []),
                    "sql_family": current.sql_family,
                    "sql_family_candidates": list(current.sql_family_candidates),
                    "row_grain_state": dict(current.row_grain_state),
                    "best_sql_text": current.best_sql_text,
                    "best_sql_shape": dict(current.best_sql_shape),
                    "best_sql_signature": current.best_sql_signature,
                    "best_sql_core_signature": current.best_sql_core_signature,
                    "best_sql_canonical_signature": current.best_sql_canonical_signature,
                    "best_sql_gap_categories": list(current.best_sql_gap_categories),
                    "best_sql_support_count": current.best_sql_support_count,
                    "sql_exploration_frozen": current.sql_exploration_frozen,
                    "frozen_sql_text": current.frozen_sql_text,
                    "frozen_sql_shape": dict(current.frozen_sql_shape),
                    "frozen_sql_signature": current.frozen_sql_signature,
                    "frozen_sql_core_signature": current.frozen_sql_core_signature,
                    "frozen_sql_canonical_signature": current.frozen_sql_canonical_signature,
                    "freeze_reason": current.freeze_reason,
                    "freeze_trigger_tool_iterations": current.freeze_trigger_tool_iterations,
                    "freeze_trigger_max_tool_iterations": current.freeze_trigger_max_tool_iterations,
                    "last_freeze_evaluation": dict(current.last_freeze_evaluation),
                },
                "runtime_profile": runtime_profile,
                "last_sql_summary": {
                    "summary_text": summary_text,
                    "sql_text": current.last_sql_text,
                    "feature_names": feature_names,
                    "gap_categories": list(current.last_gap_categories),
                    "success": current.last_sql_result_success,
                    "sql_family": current.sql_family,
                    "row_grain_state": dict(current.row_grain_state),
                },
                "last_sql_shape": last_sql_shape,
                "sql_family": current.sql_family,
                "sql_family_candidates": list(current.sql_family_candidates),
                "row_grain_state": dict(current.row_grain_state),
            }

    async def should_inject_recap(#should_inject_recap() 判断要不要提醒
        self,
        *,
        conversation_id: str,
        request_id: Optional[str],#它根据执行失败、策略偏离、局部修复模式、重复拒绝等状态判断是否需要提醒。
    ) -> bool:
        state = await self.get_state(conversation_id)
        async with self._lock:
            current = self._states[state.conversation_id]
            if current.last_recap_request_id == request_id:
                return False
            should_recap = _sql_should_emit_recap(
                current,
                policy=self.policy,
            )
            if should_recap:
                current.last_recap_request_id = request_id
                return True
            return False

    async def build_prompt_block(#生成治理提示词
        self,
        *,
        conversation_id: str,
        request_id: Optional[str],
        fallback_profile: Optional[SqlGovernanceProfile] = None,
    ) -> str:
        state = await self.get_state(conversation_id)
        async with self._lock:
            current = self._states[state.conversation_id]
            repair_snapshot = _sql_repair_strategy_snapshot(current)#得到当前应该局部修复还是结构重写，以及原因。
            return build_sql_governance_prompt_block(
                profile=current.profile,
                missing_categories=current.last_gap_categories,
                sql_exploration_frozen=current.sql_exploration_frozen,
                freeze_reason=current.freeze_reason,
                frozen_sql_signature=current.frozen_sql_signature,
                best_sql_text=current.best_sql_text,
                frozen_sql_text=current.frozen_sql_text,
                last_sql_shape=_sql_active_shape_from_state(current),
                anchor_tier=_sql_anchor_tier_from_state(current, policy=self.policy),
                sql_family=_sql_anchor_family_from_state(current),
                turn_local_repair_mode=current.turn_local_repair_mode,
                repair_strategy=repair_snapshot.get("repair_strategy"),
                repair_reason=repair_snapshot.get("repair_reason"),
            )

    async def build_recap_block(#根据当前会话状态，生成一段纠偏提醒；不需要提醒时，返回空字符串。
        self,
        *,
        conversation_id: str,
        fallback_profile: Optional[SqlGovernanceProfile] = None,
    ) -> str:
        state = await self.get_state(conversation_id)
        async with self._lock:
            current = self._states[state.conversation_id]
            repair_snapshot = _sql_repair_strategy_snapshot(current)
            if not _sql_should_emit_recap(current, policy=self.policy):
                return ""
            return build_sql_governance_recap_block(
                None,
                current.last_gap_categories,
                repair_strategy=repair_snapshot.get("repair_strategy"),
                repair_reason=repair_snapshot.get("repair_reason"),
                sql_family=_sql_anchor_family_from_state(current),
                row_grain_state=current.row_grain_state,
                last_sql_shape=current.last_sql_features,
                last_sql_text=current.last_sql_text,
                turn_local_repair_mode=current.turn_local_repair_mode,
                rejection_reason_streak=current.last_rejection_reason_count,
                )


def build_sql_governance_stack(
    policy: Optional[SqlGovernancePolicy] = None,
) -> SqlGovernanceStack:
    """Create the reusable SQL governance bundle.

    The hook enforces SQL policies at tool-execution time. The middleware
    tracks governance state and injects a short reactive SQL recap only after a
    failed attempt, a visible shape gap, or a long tool loop.
    """
    from ..hook.sql_governance import SqlGovernanceHook
    from ..middleware.sql_governance import SqlGovernanceMiddleware

    effective_policy = policy or SqlGovernancePolicy.from_env()
    manager = SqlGovernanceManager(effective_policy)
    return SqlGovernanceStack(
        policy=effective_policy,
        manager=manager,
        hook=SqlGovernanceHook(manager),
        middleware=SqlGovernanceMiddleware(manager),
    )
