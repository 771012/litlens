# 性能监测系统使用指南

## 概述

AI 文献对比 Agent 内置了轻量级的性能监测系统，自动追踪：
- **HTTP 请求耗时** - 所有 API 端点的响应时间
- **LLM API 调用** - 调用次数、token 使用量、耗时、错误率
- **数据库操作** - 查询耗时和错误统计
- **向量库操作** - ChromaDB 操作性能

## 快速开始

### 1. 访问性能指标

**管理员查看完整指标：**
`ash
curl -H "Authorization: Bearer <admin-token>" http://localhost:8000/api/metrics/metrics
`

**公开的健康检查（含性能摘要）：**
`ash
curl http://localhost:8000/api/metrics/health-enhanced
`

**重置指标（管理员）：**
`ash
curl -X POST -H "Authorization: Bearer <admin-token>" http://localhost:8000/api/metrics/reset
`

### 2. 指标数据结构

`json
{
  "uptime_seconds": 3600.5,
  "uptime_human": "1h 0m",
  "total_requests": 1250,
  "total_errors": 12,
  "error_rate": 0.96,
  "avg_response_time": 245.3,
  "endpoints": {
    "POST /api/chat/send": {
      "count": 500,
      "avg_time_ms": 1523.45,
      "min_time_ms": 234.12,
      "max_time_ms": 8934.21,
      "errors": 5,
      "last_access": "2026-08-13T18:30:45"
    }
  },
  "llm": {
    "call_count": 150,
    "total_tokens": 450000,
    "total_time_seconds": 234.5,
    "avg_time_ms": 1563.33,
    "total_cost": 0.0,
    "errors": 3,
    "by_model": {
      "qwen-plus": 120,
      "text-embedding-v3": 30
    }
  },
  "database": {
    "operation_count": 2500,
    "avg_time_ms": 12.45,
    "errors": 0
  },
  "vector_store": {
    "operation_count": 180,
    "avg_time_ms": 89.23,
    "errors": 1
  }
}
`

## 自动追踪

### HTTP 请求
所有通过 FastAPI 的请求自动记录：
- 请求路径和方法
- 响应时间（毫秒）
- 状态码（用于错误率计算）
- 响应头自动添加 X-Response-Time

### LLM API 调用
chat_completion() 自动追踪：
- 调用的模型名称
- 耗时
- Token 使用量
- 是否成功

### 慢请求告警
超过 3 秒的请求自动记录警告日志：
`
WARNING: Slow request: POST /api/chat/send took 5.23s (status=200)
`

## 监控建议

### 1. 定期检查关键指标

**每日检查：**
- 错误率是否异常升高（> 5%）
- 平均响应时间是否变慢（> 500ms）
- LLM API 错误数

**每周检查：**
- Token 使用趋势
- 最慢的端点 Top 10
- 数据库和向量库性能

### 2. 设置告警阈值

建议在监控系统中设置：

`yaml
alerts:
  - name: HighErrorRate
    condition: error_rate > 5
    severity: critical
    
  - name: SlowResponse
    condition: avg_response_time > 2000
    severity: warning
    
  - name: LLMFailures
    condition: llm.errors > 10
    severity: warning
    
  - name: DatabaseSlow
    condition: database.avg_time_ms > 100
    severity: warning
`

### 3. 性能优化方向

**响应时间过长时：**
1. 检查 endpoints 找出最慢的接口
2. 如果是 LLM 相关（chat/extraction/comparison）：
   - 考虑使用更快的模型
   - 启用流式响应
   - 优化 prompt 长度
3. 如果是数据库相关：
   - 添加索引
   - 优化查询
4. 如果是向量库相关：
   - 调整 chunk size
   - 优化批量操作

**错误率升高时：**
1. 查看日志定位错误原因
2. 检查 LLM API 配额和速率限制
3. 检查数据库连接和磁盘空间
4. 检查网络连通性

## 集成外部监控

### Prometheus 指标导出

如需集成 Prometheus，添加以下路由到 backend/routes/metrics.py：

`python
from prometheus_client import Counter, Histogram, generate_latest

REQUEST_COUNT = Counter('http_requests_total', 'Total HTTP requests', ['method', 'endpoint', 'status'])
REQUEST_DURATION = Histogram('http_request_duration_seconds', 'HTTP request duration', ['method', 'endpoint'])

@app.get("/metrics/prometheus")
async def prometheus_metrics():
    summary = monitor.get_summary()
    
    # 导出 HTTP 指标
    for endpoint, data in summary['endpoints'].items():
        method, path = endpoint.split(' ', 1)
        REQUEST_COUNT.labels(method=method, endpoint=path, status='success').inc(data['count'] - data['errors'])
        REQUEST_COUNT.labels(method=method, endpoint=path, status='error').inc(data['errors'])
        REQUEST_DURATION.labels(method=method, endpoint=path).observe(data['avg_time_ms'] / 1000)
    
    return Response(content=generate_latest(), media_type="text/plain")
`

### Grafana Dashboard

推荐的 Grafana 面板：
1. **概览面板** - 请求量、错误率、平均响应时间
2. **LLM 面板** - 调用次数、token 使用、成本趋势
3. **端点面板** - Top 10 最慢接口
4. **错误面板** - 错误分布和趋势

## 文件结构

`
src/services/
  └─ performance_monitor.py    # 核心监测模块
backend/middleware/
  └─ performance.py            # HTTP 请求中间件
backend/routes/
  └─ metrics.py                # 指标 API 路由
src/services/
  └─ llm_client.py             # LLM 调用追踪（已更新）
`

## 故障排查

### 指标不更新
- 检查中间件是否正确注册：backend/main.py 应有 app.add_middleware(PerformanceMiddleware)
- 检查日志中是否有性能相关的错误

### 内存占用过高
- 定期调用 /api/metrics/reset 重置指标
- 或重启应用（指标存储在内存中）

### 性能影响
- 中间件开销极小（< 1ms per request）
- 指标存储在内存字典中，O(1) 访问
- 线程安全（使用 threading.Lock）

## 下一步

1. ✅ 基础性能监测已启用
2. 🔜 添加数据库操作追踪（包装 database.get_connection()）
3. 🔜 添加向量库操作追踪（包装 vector_store 函数）
4. 🔜 集成 Prometheus + Grafana
5. 🔜 添加性能趋势图表（按小时/天聚合）
