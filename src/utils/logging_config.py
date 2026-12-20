# -*- coding: utf-8 -*-
"""集中日志配置"""
import os
import re
import sys
import logging
from datetime import datetime, timedelta
from pathlib import Path


# 日志默认保留天数（按行首时间戳裁剪，只保留最近 N 天）
DEFAULT_LOG_RETENTION_DAYS = 7
# 日志文件体积硬上限（MB），防止故障刷屏把磁盘写满
DEFAULT_LOG_MAX_MB = 50
# 行首时间戳，与 formatter 的 %(asctime)s 前缀一致（允许后面带毫秒）
_TIMESTAMP_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})")


def _parse_timestamp(line: str):
    """解析行首时间戳；非日志起始行（如异常堆栈续行）返回 None"""
    match = _TIMESTAMP_RE.match(line)
    if not match:
        return None
    try:
        return datetime.strptime(
            f"{match.group(1)} {match.group(2)}", "%Y-%m-%d %H:%M:%S"
        )
    except ValueError:
        return None


def _group_entries(lines):
    """按时间戳把日志行分组：每条记录带上它后面的续行

    文件开头没有时间戳的续行（上一条记录已被裁掉的残留）直接丢弃。
    """
    entries = []
    for line in lines:
        timestamp = _parse_timestamp(line)
        if timestamp is not None:
            entries.append((timestamp, [line]))
        elif entries:
            entries[-1][1].append(line)
    return entries


class DailyRetentionFileHandler(logging.FileHandler):
    """按天数保留的日志文件 handler

    写入时正常追加；超过 retention_days 的旧日志会被裁掉，并用 max_bytes
    兜底限制文件体积（防止故障刷屏）。裁剪以行首时间戳为界，多行日志
    （如异常堆栈）整体保留或删除，不会截断半条记录。
    """

    def __init__(
        self,
        filename,
        mode: str = "a",
        encoding: str = "utf-8",
        delay: bool = False,
        retention_days: int = DEFAULT_LOG_RETENTION_DAYS,
        max_bytes: int = None,
    ):
        super().__init__(filename, mode=mode, encoding=encoding, delay=delay)
        self.retention_days = max(1, int(retention_days))
        self.max_bytes = max_bytes
        self._current_day = datetime.now().date()
        self._bytes_since_prune = 0
        self._prune()

    def emit(self, record):
        try:
            msg = self.format(record)
            if self.stream is None:
                self.stream = self._open()
            self.stream.write(msg + self.terminator)
            self.flush()
        except RecursionError:
            raise
        except Exception:
            self.handleError(record)
            return

        self._bytes_since_prune += len((msg + self.terminator).encode("utf-8"))
        if self._should_prune():
            self._prune()

    def _should_prune(self) -> bool:
        if datetime.now().date() != self._current_day:
            return True
        if self.max_bytes and self._bytes_since_prune >= self.max_bytes:
            return True
        return False

    def _prune(self) -> None:
        """裁剪日志：先按保留天数，再按体积上限（都不会截断单条记录）"""
        if self.stream is not None:
            self.stream.flush()
            self.stream.close()
            self.stream = None

        self._current_day = datetime.now().date()
        self._bytes_since_prune = 0

        path = Path(self.baseFilename)
        try:
            with path.open(encoding=self.encoding or "utf-8", errors="replace") as f:
                lines = f.readlines()
        except FileNotFoundError:
            return

        entries = _group_entries(lines)
        if not entries:
            return

        cutoff = datetime.now() - timedelta(days=self.retention_days)
        kept = [entry for entry in entries if entry[0] >= cutoff]

        if self.max_bytes:
            total = sum(len(line) for _, group in kept for line in group)
            while len(kept) > 1 and total > self.max_bytes:
                _, group = kept.pop(0)
                total -= sum(len(line) for line in group)

        kept_lines = [line for _, group in kept for line in group]
        if kept_lines == lines:
            return

        with path.open("w", encoding=self.encoding or "utf-8", newline="") as f:
            f.writelines(kept_lines)


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    """读取整数环境变量，缺失或非法时回退默认值"""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _resolve_retention_days(retention_days) -> int:
    """解析保留天数：显式参数 > 环境变量 LOG_RETENTION_DAYS > 默认值"""
    if retention_days is not None:
        try:
            return max(1, int(retention_days))
        except (TypeError, ValueError):
            return DEFAULT_LOG_RETENTION_DAYS
    return _env_int("LOG_RETENTION_DAYS", DEFAULT_LOG_RETENTION_DAYS)


def _resolve_max_bytes(max_bytes) -> int:
    """解析体积上限：显式参数 > 环境变量 LOG_MAX_MB > 默认值"""
    if max_bytes is not None:
        try:
            return max(1, int(max_bytes))
        except (TypeError, ValueError):
            return DEFAULT_LOG_MAX_MB * 1024 * 1024
    return _env_int("LOG_MAX_MB", DEFAULT_LOG_MAX_MB) * 1024 * 1024


def setup_logging(
    log_level: str = "INFO",
    log_file: str = None,
    retention_days: int = None,
    max_bytes: int = None,
):
    """配置全局日志系统

    Args:
        log_level: 日志级别 (DEBUG/INFO/WARNING/ERROR)
        log_file: 日志文件路径，None 则只输出到控制台
        retention_days: 日志保留天数，None 时读环境变量 LOG_RETENTION_DAYS，
            仍无则用 DEFAULT_LOG_RETENTION_DAYS
        max_bytes: 日志文件体积上限（字节），None 时读环境变量 LOG_MAX_MB
    """
    level = getattr(logging, log_level.upper(), logging.INFO)
    resolved_days = _resolve_retention_days(retention_days)
    resolved_max_bytes = _resolve_max_bytes(max_bytes)
    
    # 日志格式
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"
    formatter = logging.Formatter(fmt, datefmt=datefmt)
    
    # 根 logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    
    # 清除已有 handler
    root_logger.handlers.clear()
    
    # 控制台 handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # 文件 handler
    if log_file:
        log_dir = Path(log_file).parent
        log_dir.mkdir(parents=True, exist_ok=True)
        
        file_handler = DailyRetentionFileHandler(
            log_file,
            encoding="utf-8",
            retention_days=resolved_days,
            max_bytes=resolved_max_bytes,
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
    
    # 降低第三方库日志级别
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("chromadb").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    
    logging.info(
        f"日志系统已初始化 (级别: {log_level}, 文件: {log_file}, "
        f"保留 {resolved_days} 天, 上限 {resolved_max_bytes // (1024 * 1024)}MB)"
    )
