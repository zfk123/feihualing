from enum import Enum


class RoomStatus(str, Enum):
    WAITING = "WAITING"
    PLAYING = "PLAYING"
    FINISHED = "FINISHED"
    CLOSED = "CLOSED"


class KeywordMode(str, Enum):
    RANDOM = "RANDOM"
    CUSTOM = "CUSTOM"


class BotDifficulty(str, Enum):
    EASY = "EASY"
    NORMAL = "NORMAL"
    HARD = "HARD"


class GameStatus(str, Enum):
    PLAYING = "PLAYING"
    FINISHED = "FINISHED"


class EndReason(str, Enum):
    TIMEOUT = "TIMEOUT"
    RESIGNED = "RESIGNED"
    INVALID_POEM = "INVALID_POEM"
    DUPLICATE_POEM = "DUPLICATE_POEM"
    MISSING_KEYWORD = "MISSING_KEYWORD"
    PLAYER_DISCONNECTED = "PLAYER_DISCONNECTED"  # 保留枚举，当前规则未启用
    NORMAL = "NORMAL"


class MistakeErrorType(str, Enum):
    POEM_NOT_FOUND = "POEM_NOT_FOUND"
    KEYWORD_MISSING = "KEYWORD_MISSING"
    DUPLICATE = "DUPLICATE"


class VerificationStatus(str, Enum):
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    DISPUTED = "DISPUTED"
    REJECTED = "REJECTED"


class QualityFlag(str, Enum):
    OK = "OK"
    ANOMALY = "ANOMALY"
