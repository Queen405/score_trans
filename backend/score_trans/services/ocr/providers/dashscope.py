"""百炼文字识别始终请求结构化结果，长度由服务端决定。"""

from .openai_compatible import OpenAICompatibleOCRProvider


class DashScopeOCRProvider(OpenAICompatibleOCRProvider):
    provider_name = "dashscope"
    default_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    default_model = "qwen-vl-ocr"
    max_tokens = None
    supports_plain_ocr = False
