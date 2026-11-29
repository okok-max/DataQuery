"""Tool for visualizing DataFrame data from CSV files."""

from typing import Optional, Type, List
import logging
import pandas as pd
from pydantic import BaseModel, Field

from DataQuery.core.tool import Tool, ToolContext, ToolResult
from DataQuery.components import (
    UiComponent,
    ChartComponent,
    NotificationComponent,
    ComponentType,
    SimpleTextComponent,
)

from .file_system import FileSystem, LocalFileSystem
from DataQuery.integrations.plotly import PlotlyChartGenerator

logger = logging.getLogger(__name__)


class VisualizeDataArgs(BaseModel):
    """Arguments for visualize_data tool."""

    filename: str = Field(description="Name of the CSV file to visualize")
    title: Optional[str] = Field(
        default=None, description="Optional title for the chart"
    )
    chart_type: Optional[str] = Field(
        default=None,
        description="Optional preferred chart type (bar, grouped_bar, pie, donut, scatter, line, histogram, table)",
    )


class VisualizeDataTool(Tool[VisualizeDataArgs]):
    """Tool that reads CSV files and generates visualizations using dependency injection."""

    def __init__(
        self,
        file_system: Optional[FileSystem] = None,
        plotly_generator: Optional[PlotlyChartGenerator] = None,
    ):
        """Initialize the tool with FileSystem and PlotlyChartGenerator.

        Args:
            file_system: FileSystem implementation for reading CSV files (defaults to LocalFileSystem)
            plotly_generator: PlotlyChartGenerator for creating Plotly charts (defaults to PlotlyChartGenerator())
        """
        self.file_system = file_system or LocalFileSystem()
        self.plotly_generator = plotly_generator or PlotlyChartGenerator()

    @property
    def name(self) -> str:
        return "visualize_data"

    @property
    def description(self) -> str:
        return "Create a visualization from a CSV file. The tool automatically selects an appropriate chart type based on the data."

    @property
    def access_groups(self) -> List[str]:
        return []
    
    def get_args_schema(self) -> Type[VisualizeDataArgs]:
        return VisualizeDataArgs

    async def execute(
        self, context: ToolContext, args: VisualizeDataArgs
    ) -> ToolResult:
        """Read CSV file and generate visualization."""
        try:
            logger.info(f"Starting visualization for file: {args.filename}")

            # Read the CSV file using FileSystem
            csv_content = await self.file_system.read_file(args.filename, context)
            logger.info(f"Read {len(csv_content)} bytes from CSV file")

            # Parse CSV into DataFrame
            import io

            df = pd.read_csv(io.StringIO(csv_content))
            logger.info(
                f"Parsed DataFrame with shape {df.shape}, columns: {df.columns.tolist()}, dtypes: {df.dtypes.to_dict()}"
            )

            # Generate title
            title = args.title or f"Visualization of {args.filename}"
            """
            VisualizeDataTool 把 run_sql 保存的查询结果 从 CSV 转成 Plotly 图表。两个工具通过文件名衔接。
1. 接收文件名并读入数据。 run_sql 执行 SQL 后会保存 CSV，并把文件名告诉模型。模型如果要画图，就通过 Function Calling 把 filename 传给 visualize_data，也可以传 title 和 chart_type。工具从同一个结果目录读取文件，用 pd.read_csv() 转成 DataFrame。 [保存 CSV (line 78)](C:/Users/LKZ666/Desktop/aagent/QueryMind-main/src/DataQuery/tools/run_sql.py:78) · [读取 CSV (line 68)](C:/Users/LKZ666/Desktop/aagent/QueryMind-main/src/DataQuery/tools/visualize_data.py:68)
2. 按数据选图并生成图表。 PlotlyChartGenerator.generate_chart() 根据列类型、列名等信息识别维度和数值指标。传了图表类型时优先尝试指定类型。自动选图时，识别到日期和数值列可以生成折线图，一个地区维度加一个销售额指标可以生成柱状图。生成器返回 Plotly 图表数据和实际生成的图表类型。 [图表选择逻辑 (line 65)](C:/Users/LKZ666/Desktop/aagent/QueryMind-main/src/DataQuery/integrations/plotly/chart_generator.py:65)
3. 把图表交给前端。 工具把图表数据放进 ChartComponent，前端据此渲染。模型通过 result_for_llm 收到一段简短的执行反馈，比如生成了什么图、用了多少行和多少列。 [结果封装 (line 99)](C:/Users/LKZ666/Desktop/aagent/QueryMind-main/src/DataQuery/tools/visualize_data.py:99)
用「查上季度各地区的销售额，并画成柱状图」举例，`run_sql` 先查出「地区、销售额」并保存 CSV。`visualize_data` 读取这份 CSV，把地区放在横轴、销售额放在纵轴。当前 my_agent.py 把 visualize_data 注册给了 admin 用户组。 [工具注册 (line 132)](C:/Users/LKZ666/Desktop/aagent/QueryMind-main/my_agent.py:132)"""

            # Generate chart using PlotlyChartGenerator
            logger.info("Generating chart...")
            chart_dict, actual_chart_type = self.plotly_generator.generate_chart(
                df, title, args.chart_type
            )
            logger.info(
                f"Chart generated, type: {type(chart_dict)}, keys: {list(chart_dict.keys()) if isinstance(chart_dict, dict) else 'N/A'}, actual_chart_type: {actual_chart_type}"
            )

            # Create result message
            row_count = len(df)
            col_count = len(df.columns)
            result = (
                f"Created {actual_chart_type} visualization from '{args.filename}' "
                f"({row_count} rows, {col_count} columns)."
            )

            # Create ChartComponent
            logger.info("Creating ChartComponent...")
            chart_component = ChartComponent(
                chart_type=actual_chart_type,
                data=chart_dict,
                title=title,
                config={
                    "data_shape": {"rows": row_count, "columns": col_count},
                    "source_file": args.filename,
                    "requested_chart_type": args.chart_type,
                    "actual_chart_type": actual_chart_type,
                },
            )
            logger.info("ChartComponent created successfully")

            logger.info("Creating ToolResult...")
            tool_result = ToolResult(
                success=True,
                result_for_llm=result,
                ui_component=UiComponent(
                    rich_component=chart_component,
                    simple_component=SimpleTextComponent(text=result),
                ),
                metadata={
                    "filename": args.filename,
                    "rows": row_count,
                    "columns": col_count,
                    "requested_chart_type": args.chart_type,
                    "actual_chart_type": actual_chart_type,
                    "chart": chart_dict,
                },
            )
            logger.info("ToolResult created successfully")
            return tool_result

        except FileNotFoundError as e:
            logger.error(f"File not found: {args.filename}", exc_info=True)
            error_message = f"File not found: {args.filename}"
            return ToolResult(
                success=False,
                result_for_llm=error_message,
                ui_component=UiComponent(
                    rich_component=NotificationComponent(
                        type=ComponentType.NOTIFICATION,
                        level="error",
                        message=error_message,
                    ),
                    simple_component=SimpleTextComponent(text=error_message),
                ),
                error=str(e),
                metadata={"error_type": "file_not_found"},
            )
        except pd.errors.ParserError as e:
            logger.error(f"CSV parse error for {args.filename}", exc_info=True)
            error_message = f"Failed to parse CSV file '{args.filename}': {str(e)}"
            return ToolResult(
                success=False,
                result_for_llm=error_message,
                ui_component=UiComponent(
                    rich_component=NotificationComponent(
                        type=ComponentType.NOTIFICATION,
                        level="error",
                        message=error_message,
                    ),
                    simple_component=SimpleTextComponent(text=error_message),
                ),
                error=str(e),
                metadata={"error_type": "csv_parse_error"},
            )
        except ValueError as e:
            logger.error(f"Visualization error for {args.filename}", exc_info=True)
            error_message = f"Cannot visualize data: {str(e)}"
            return ToolResult(
                success=False,
                result_for_llm=error_message,
                ui_component=UiComponent(
                    rich_component=NotificationComponent(
                        type=ComponentType.NOTIFICATION,
                        level="error",
                        message=error_message,
                    ),
                    simple_component=SimpleTextComponent(text=error_message),
                ),
                error=str(e),
                metadata={"error_type": "visualization_error"},
            )
        except Exception as e:
            logger.error(
                f"Unexpected error creating visualization for {args.filename}",
                exc_info=True,
            )
            error_message = f"Error creating visualization: {str(e)}"
            return ToolResult(
                success=False,
                result_for_llm=error_message,
                ui_component=UiComponent(
                    rich_component=NotificationComponent(
                        type=ComponentType.NOTIFICATION,
                        level="error",
                        message=error_message,
                    ),
                    simple_component=SimpleTextComponent(text=error_message),
                ),
                error=str(e),
                metadata={"error_type": "general_error"},
            )
