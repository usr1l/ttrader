from app.config import get_settings
from app.data.provider import DataProvider
from app.data.yfinance_provider import YFinanceProvider

_provider_instance: DataProvider | None = None


def get_data_provider() -> DataProvider:
    global _provider_instance
    if _provider_instance:
        return _provider_instance

    settings = get_settings()
    if settings.default_data_provider == "yfinance":
        _provider_instance = YFinanceProvider()
        return _provider_instance

    _provider_instance = YFinanceProvider()
    return _provider_instance
