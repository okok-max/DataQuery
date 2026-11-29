"""
FastAPI server factory for DataQuery Agents.
"""

import inspect
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from ..base import ChatHandler
from .routes import register_chat_routes, register_metrics_routes, register_schema_routes

import logging

logger = logging.getLogger(__name__)


class DataQueryFastAPIServer:#DataQuery 后端服务器的组装入口的一部分
    """FastAPI server factory for DataQuery Agents."""

    def __init__(self, agent: Any, config: Optional[Dict[str, Any]] = None):
        """Initialize FastAPI server.

        Args:
            agent: The agent to serve
            config: Optional server configuration
        """
        self.agent = agent#保存已经配置好的 Agent。后续聊天请求最终由它处理。
        self.config = config or {}#保存服务器配置；没有传配置时使用空字典。
        self.chat_handler = ChatHandler(agent)#创建聊天处理器，并把同一个 Agent 传进去。前面学习的调用链就连接起来了

    def _find_schema_memory_from_workflow(self):#它尝试找到工作流内部使用的 SchemaMemory 实例。
        """Extract schema_memory from workflow_handler if available.
        
        Returns:
            SchemaMemory instance if found, None otherwise
        """
        if not hasattr(self.agent, 'workflow_handler') or self.agent.workflow_handler is None:
            return None#没有工作流就直接返回
            
        wh = self.agent.workflow_handler
        # Handle CompositeWorkflowHandler which has _handlers list
        if hasattr(wh, '_handlers'):
            for handler in wh._handlers:
                if handler.__class__.__name__ == 'SchemaInitWorkflow':
                    engine = getattr(handler, '_engine', None)
                    if engine is not None:
                        return getattr(engine, '_schema_memory', None)
        
        # Handle single workflow handler
        if hasattr(wh, '_engine'):
            return getattr(wh._engine, '_schema_memory', None)
            
        return None

    @asynccontextmanager
    async def _lifespan_handler(self, app: FastAPI):#FastAPI 应用启动和关闭时的操作：它把这个包含 yield 的异步函数转换成异步上下文管理器。
        """Lifespan context manager for application startup/shutdown.
        
        Handles SchemaMemory cold-start initialization on application startup.
        """
        schema_mem = None
        
        # Find SchemaMemory from multiple sources
        # 1. Check agent.schema_memory directly
        if hasattr(self.agent, 'schema_memory') and self.agent.schema_memory is not None:
            schema_mem = self.agent.schema_memory#如果 Agent 没有配置，再尝试从工作流内部查找：
        # 2. Check workflow_handler (CompositeWorkflowHandler -> SchemaInitWorkflow -> engine)
        elif hasattr(self.agent, 'workflow_handler'):
            schema_mem = self._find_schema_memory_from_workflow()
        
        # Startup: Initialize SchemaMemory if found
        if schema_mem is not None:
            try:
                logger.info("Initializing SchemaMemory on startup...")
                if hasattr(schema_mem, 'initialize'):
                    await schema_mem.initialize()#找到实例后，如果它有 initialize 方法，就等待初始化完成，再继续启动
                logger.info("SchemaMemory initialized successfully")
            except Exception as e:
                logger.warning(f"SchemaMemory initialization failed on startup: {e}")
                # Don't fail startup if schema init fails
        else:
            logger.info("No SchemaMemory found - use /init_schema command to initialize manually")
        
        yield#应用正常运行期间
        #正常关闭时的清理阶段
        # Shutdown: cleanup SchemaMemory if found
        if schema_mem is not None:
            if hasattr(schema_mem, 'close'):
                try:
                    close_result = schema_mem.close()
                    if inspect.isawaitable(close_result):
                        await close_result
                    logger.info("SchemaMemory closed")
                except Exception as e:
                    logger.warning(f"SchemaMemory close failed: {e}")

    def create_app(self) -> FastAPI:#把 Agent、生命周期管理、中间件和各类接口组装成一个 FastAPI 应用，并返回它。
        """Create configured FastAPI app.

        Returns:
            Configured FastAPI application
        """
        # Create lifespan context manager for startup/shutdown
        async def lifespan(app: FastAPI):
            async with self._lifespan_handler(app):#连接启动和关闭逻辑
                yield
        
        # Create FastAPI app
        app_config = self.config.get("fastapi", {})#从服务器配置中读取 FastAPI 的配置字典
        app = FastAPI(#. 创建 FastAPI 应用
            title="DataQuery Agents API",
            description="API server for the DataQuery Agents framework",
            version="0.1.0",
            lifespan=lifespan,  # Add lifespan handler
            **app_config,
        )

        # Configure CORS if enabled
        cors_config = self.config.get("cors", {})#配置 CORS，允许前端跨域请求
        if cors_config.get("enabled", True):#端口不同，浏览器会把它们视为不同来源。CORS 用于告诉浏览器哪些来源可以访问后端
            cors_params = {k: v for k, v in cors_config.items() if k != "enabled"}#复制配置，同时去掉 enabled。因为它是本项目控制是否启用 CORS 的开关，不是传给中间件的参数。

            # Set sensible defaults
            cors_params.setdefault("allow_origins", ["*"])#允许访问的前端来源
            cors_params.setdefault("allow_credentials", True)#是否允许带凭据的跨域访问，例如 Cookie
            cors_params.setdefault("allow_methods", ["*"])#允许的 HTTP 方法，例如 GET、POST
            cors_params.setdefault("allow_headers", ["*"])#允许的请求头

            app.add_middleware(CORSMiddleware, **cors_params)#CORS 中间件会处理跨域相关的请求和响应。它不负责检查用户是否为管理员，管理员权限仍由之前的 _check_admin() 判断。

        # Add static file serving in dev mode在开发模式下，让浏览器可以通过 /static/... 访问服务器上的静态文件，例如图片、CSS 和 JavaScript。
        dev_mode = self.config.get("dev_mode", False)#判断是否开启开发模式
        if dev_mode:
            static_folder = self.config.get("static_folder", "static")#获取静态文件目录
            try:
                import os

                if os.path.exists(static_folder):#判断路径是否存在
                    app.mount(#把目录挂载到 /static 路径下，让浏览器可以访问
                        "/static", StaticFiles(directory=static_folder), name="static"
                    )
            except Exception:
                pass  # Static files not available

        # Register routes注册聊天、监控、表结构管理接口
        register_chat_routes(app, self.chat_handler, self.config)
        register_metrics_routes(app, self.agent, self.config)
        register_schema_routes(app, self.agent, self.config)

        # Add health check
        @app.get("/health")#注册健康检查接口，然后返回创建好的 FastAPI 应用。
        async def health_check() -> Dict[str, str]:
            return {"status": "healthy", "service": "dataquery"}

        return app

    def run(self, **kwargs: Any) -> None:
        """Run the FastAPI server.

        This method automatically detects if running in an async environment
        (Jupyter, Colab, IPython, etc.) and handles accordingly.

        Args:
            **kwargs: Arguments passed to uvicorn configuration
        """
        import sys#获取当前 Python 解释器、检查已加载的模块
        import asyncio
        import uvicorn#运行 FastAPI 应用的服务器

        # Check if we're in an environment with a running event loop FIRST
        in_async_env = False#检查当前线程是否已有事件循环
        try:
            asyncio.get_running_loop()#尝试获取当前线程正在运行的事件循环：
            in_async_env = True#获取成功：说明当前已有事件循环。
        except RuntimeError:
            in_async_env = False

        # If in async environment, apply nest_asyncio BEFORE creating the app
        if in_async_env:#已有事件循环时，应用兼容补丁
            try:
                import nest_asyncio#通常不能在已有事件循环运行时，再直接使用 asyncio.run() 启动另一个循环。
#这段代码尝试通过 nest_asyncio 修改事件循环行为，让后面的嵌套运行方式能够工作
                nest_asyncio.apply()
            except ImportError:
                print("Warning: nest_asyncio not installed. Installing...")
                import subprocess

                subprocess.check_call(
                    [sys.executable, "-m", "pip", "install", "nest_asyncio"]#它会调用当前 Python 解释器执行：
                )
                import nest_asyncio

                nest_asyncio.apply()

        # Now create the app after nest_asyncio is applied
        app = self.create_app()#创建 FastAPI 应用

        # Set defaults
        run_kwargs = {"host": "0.0.0.0", "port": 8000, "log_level": "info", **kwargs}

        # Get the port and other config from run_kwargs
        port = run_kwargs.get("port", 8000)
        host = run_kwargs.get("host", "0.0.0.0")
        log_level = run_kwargs.get("log_level", "info")#供后面的 Colab 配置和异步启动分支使用。

        # Check if we're specifically in Google Colab for port forwarding
        in_colab = "google.colab" in sys.modules

        if in_colab:
            try:
                from google.colab import output

                output.serve_kernel_port_as_window(port)#请求 Colab 为该端口提供浏览器访问窗口。
                from google.colab.output import eval_js

                print("Your app is running at:")
                print(eval_js(f"google.colab.kernel.proxyPort({port})"))#获取并打印 Colab 对应的代理访问地址。
            except Exception as e:
                print(f"Warning: Could not set up Colab port forwarding: {e}")
                print(f"Your app is running at: http://localhost:{port}")
        else:
            print("Your app is running at:")
            print(f"http://localhost:{port}")

        if in_async_env:
            # In Jupyter/Colab, create config with loop="asyncio" and use asyncio.run()
            config = uvicorn.Config(#uvicorn.Config(...)：创建服务器配置。
                app, host=host, port=port, log_level=log_level, loop="asyncio"
            )
            server = uvicorn.Server(config)#uvicorn.Server(config)：创建服务器实例
            asyncio.run(server.serve())#asyncio.run(server.serve())：运行服务器，使用前面应用的事件循环补丁。
        else:
            # Normal execution outside of Jupyter/Colab
            uvicorn.run(app, **run_kwargs)
