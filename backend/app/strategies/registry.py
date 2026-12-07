from sqlalchemy.orm import Session

from app.models.db import StrategyConfig
from app.strategies.base import BaseStrategy
from app.strategies.opening_range_breakout import OpeningRangeBreakoutStrategy
from app.strategies.moving_average import MovingAverageStrategy
from app.strategies.rsi_divergence import RSIDivergenceStrategy
from app.strategies.trend_breakout import DonchianEMATrendStrategy
from app.strategies.volume_surge import VolumeSurgeStrategy
from app.strategies.volatility_expansion import VolatilityExpansionStrategy
from app.strategies.vwap_cross import VWAPCrossStrategy


class StrategyRegistry:
    def __init__(self) -> None:
        self._strategies: dict[str, BaseStrategy] = {
            "vwap_cross": VWAPCrossStrategy(),
            "rsi_divergence": RSIDivergenceStrategy(),
            "moving_average": MovingAverageStrategy(),
            "volume_surge": VolumeSurgeStrategy(),
            "opening_range_breakout": OpeningRangeBreakoutStrategy(),
            "volatility_expansion": VolatilityExpansionStrategy(),
            "donchian_ema_trend": DonchianEMATrendStrategy(),
        }

    def all(self) -> list[BaseStrategy]:
        return list(self._strategies.values())

    def get(self, name: str) -> BaseStrategy | None:
        return self._strategies.get(name)

    def ensure_defaults(self, db: Session) -> None:
        for strategy in self._strategies.values():
            existing = db.query(StrategyConfig).filter(StrategyConfig.name == strategy.name).first()
            if existing:
                continue
            db.add(
                StrategyConfig(
                    name=strategy.name,
                    weight=strategy.default_weight,
                    enabled=True,
                    parameters={},
                    backtest_win_rate=0.0,
                    backtest_profit_factor=0.0,
                )
            )
        db.commit()


registry = StrategyRegistry()
