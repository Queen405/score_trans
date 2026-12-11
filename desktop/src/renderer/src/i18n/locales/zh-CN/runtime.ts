const runtime = {
  history: {
    defaultLabel: '历史记录',
  },
  preview: {
    liveFailed: '即时预览失败',
  },
  render: {
    requestExpired: '渲染请求已过期',
  },
  api: {
    networkError: '网络错误',
    streamCancelled: '任务进度流已取消',
    progressCallbackFailed: '任务进度回调失败',
    taskMissing: '任务不存在或已过期，请重新识别',
    taskFailed: '任务失败',
    queryStatusUnavailable: '无法查询任务状态',
    statusQueryFailed: '任务状态查询失败：{message}',
    streamUnsupported: '浏览器不支持流式响应',
    streamInterrupted: '任务进度流中断，继续使用轮询',
    aiInterrupted: 'AI 响应中断',
  },
}

export default runtime
