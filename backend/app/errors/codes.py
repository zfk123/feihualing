"""统一业务错误码表。HTTP 状态与错误类别对齐。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorDef:
    code: int
    http_status: int
    message: str


class Err:
    # 通用
    VALIDATION_ERROR = ErrorDef(1000, 400, "参数校验失败")
    UNAUTHORIZED = ErrorDef(1001, 401, "未登录或登录已失效")
    FORBIDDEN = ErrorDef(1002, 403, "无权限执行该操作")
    NOT_FOUND = ErrorDef(1003, 404, "资源不存在")
    CONFLICT = ErrorDef(1004, 409, "状态冲突")
    INTERNAL_ERROR = ErrorDef(1005, 500, "服务器内部错误")

    # 认证 / 用户
    USERNAME_TAKEN = ErrorDef(1101, 409, "用户名已存在")
    INVALID_CREDENTIALS = ErrorDef(1102, 401, "用户名或密码错误")
    ACCOUNT_DISABLED = ErrorDef(1103, 403, "账号已停用")
    OLD_PASSWORD_INCORRECT = ErrorDef(1104, 400, "原密码不正确")

    # 房间
    ROOM_NOT_FOUND = ErrorDef(2001, 404, "房间不存在")
    ROOM_FULL = ErrorDef(2002, 409, "房间人数已满")
    ROOM_NOT_WAITING = ErrorDef(2003, 409, "房间不在等待状态")
    NOT_ROOM_HOST = ErrorDef(2004, 403, "仅房主可执行该操作")
    NOT_IN_ROOM = ErrorDef(2005, 403, "你不在该房间中")
    CANNOT_LEAVE_PLAYING = ErrorDef(2006, 409, "对局进行中不可离开房间，请使用放弃本局")
    INVALID_KEYWORD = ErrorDef(2007, 400, "自定义令字不合法")
    NOT_ENOUGH_PLAYERS = ErrorDef(2008, 409, "需要恰好两名玩家才能开始游戏")

    # 对局
    GAME_NOT_FOUND = ErrorDef(3001, 404, "对局不存在")
    NOT_GAME_PARTICIPANT = ErrorDef(3002, 403, "你不是本局参与者")
    GAME_NOT_PLAYING = ErrorDef(3003, 409, "对局已结束")
    NOT_YOUR_TURN = ErrorDef(3004, 409, "还未轮到你行动")

    # 错题本
    MISTAKE_NOT_FOUND = ErrorDef(4001, 404, "错题记录不存在")

    # 诗词
    POEM_NOT_FOUND = ErrorDef(5001, 404, "作品不存在")
    KEYWORD_NOT_FOUND = ErrorDef(5002, 404, "令字不存在")
    POEM_DUPLICATE = ErrorDef(5003, 409, "诗词库中已存在相同作品（标题、作者、正文一致）")
    POEM_NOT_OWNED = ErrorDef(5004, 403, "只能管理自己添加的诗词")
