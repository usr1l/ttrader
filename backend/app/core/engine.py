from app.core.aggregator import SignalAggregator
from app.core.position_sizer import PositionSizer
from app.core.scanner import MarketScanner
from app.data.factory import get_data_provider
from app.strategies.registry import registry

aggregator = SignalAggregator()
position_sizer = PositionSizer(default_risk_pct=0.01)
scanner = MarketScanner(
    provider=get_data_provider(),
    registry=registry,
    aggregator=aggregator,
    position_sizer=position_sizer,
)
