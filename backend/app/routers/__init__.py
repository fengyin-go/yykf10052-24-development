"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, verification

# 专用路由放在通用 /api/{module} 之前注册，避免 /api/verify/... 被动态模块路径抢先匹配。
ROUTERS = [verification, resource]
