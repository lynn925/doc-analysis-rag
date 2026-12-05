"""FastAPI 应用入口（M0 脚手架）。

本文件职责：
1. 用「应用工厂模式」create_app() 装配 FastAPI 实例
2. 在模块加载时实例化 app，供 uvicorn 加载（uvicorn app.main:app）
3. 提供 __main__ 兜底入口，方便 python -m app.main 直接启动
"""
# FastAPI 框架核心类
from fastapi import FastAPI

# 业务路由（M0：健康检查；M1：上传 + 文档管理；M3：RAG 聊天；M8：纯检索）
from app.api.health import router as health_router
from app.api.upload import router as upload_router
from app.api.chat import router as chat_router
from app.api.search import router as search_router
# 应用配置（从 .env 读取，含 APP_HOST / APP_PORT / CORS_ORIGINS 等）
from app.core.config import settings
# CORS 中间件配置函数（允许前端 5173 跨域访问后端 8000）
from app.core.cors import setup_cors
# M7 统一异常处理
from app.core.errors import register_exception_handlers


def create_app() -> FastAPI:
    """应用工厂：创建并装配一个 FastAPI 实例。

    采用工厂模式的好处：
    - 易于测试：可针对不同测试场景创建独立实例
    - 多环境友好：dev / staging / prod 可传入不同配置
    - 避免 import 副作用：模块被 import 时不会自动启动应用
    """
    # 1) 创建 FastAPI 核心实例（这三个字段会显示在 /docs Swagger UI 顶部）
    app = FastAPI(
        title="Doc Analysis RAG",                              # API 名称
        version="0.1.0",                                       # API 版本
        description="文档智能分析工具 - 后端 API（M0 脚手架）",  # API 描述
    )

    # 2) 装载 CORS 中间件（必须先于路由注册）
    #    允许 http://localhost:5173 (Vite) 跨域访问本服务
    setup_cors(app)

    # 2.5) M7: 注册全局异常 handler（AppException → {code, message, detail}）
    register_exception_handlers(app)

    # 3) 注册业务路由：每个 router 内部用 @router.get/post("xxx") 定义路径，
    #    加上 prefix="/api" 后实际路径为 /api/xxx
    #    - health_router：/api/health
    #    - upload_router：/api/upload, /api/documents, /api/documents/{id}
    #    - search_router：/api/search（纯检索，供外部 Agent 调用）
    app.include_router(health_router, prefix="/api")
    app.include_router(upload_router, prefix="/api")
    app.include_router(chat_router, prefix="/api")
    app.include_router(search_router, prefix="/api")

    # 4) 注册根路径 / 的处理器（直接定义在工厂内，方便后续按环境调整）
    @app.get("/")
    async def root() -> dict:
        """根路径：返回 API 基础信息，便于人工/脚本快速确认服务在线。"""
        return {
            "message": "Doc Analysis RAG API",  # 欢迎语
            "stage": "M0-scaffold",             # 当前里程碑（运维一眼看出部署版本）
            "docs": "/docs",                    # Swagger UI 文档地址
            "health": "/api/health",            # 健康检查地址
        }

    return app


# 在模块加载阶段就创建 app 实例，供 uvicorn 命令加载
# uvicorn app.main:app 中的 ":app" 正是引用这里的变量
app = create_app()


if __name__ == "__main__":
    # 兜底入口：支持 `python -m app.main` 直接启动（一般不常用）
    import uvicorn

    uvicorn.run(
        "app.main:app",                # 指向本文件的 app 变量
        host=settings.app_host,        # 从配置读取，默认 0.0.0.0（监听所有网卡）
        port=settings.app_port,        # 从配置读取，默认 8000
        reload=True,                   # 开发模式：代码改动自动重启（生产环境应关闭）
    )
