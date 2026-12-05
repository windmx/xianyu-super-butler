"""
极验验证码配置

captcha_id / private_key 必须通过环境变量配置；未配置时相关验证方式不可用。
"""
import os


class GeetestConfig:
    """极验验证码配置类"""

    # 极验分配的 captcha_id / 私钥：无内置默认值，避免密钥随仓库泄露
    CAPTCHA_ID = (os.getenv("GEETEST_CAPTCHA_ID") or "").strip()
    PRIVATE_KEY = (os.getenv("GEETEST_PRIVATE_KEY") or "").strip()

    # 用户标识（可选）
    USER_ID = os.getenv("GEETEST_USER_ID", "xianyu_system")

    # 客户端类型：web, h5, native, unknown
    CLIENT_TYPE = "web"

    # API地址
    API_URL = "http://api.geetest.com"
    REGISTER_URL = "/register.php"
    VALIDATE_URL = "/validate.php"

    # 请求超时时间（秒）
    TIMEOUT = 5

    # SDK版本
    VERSION = "python-fastapi:1.0.0"

    @classmethod
    def is_configured(cls) -> bool:
        return bool(cls.CAPTCHA_ID and cls.PRIVATE_KEY)
