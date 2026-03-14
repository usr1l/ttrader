from dataclasses import dataclass


@dataclass
class PositionSizingResult:
    recommended_shares: int
    position_value: float
    risk_amount: float
    reward_risk_ratio: float
    estimated_success_pct: float


class PositionSizer:
    def __init__(self, default_risk_pct: float = 0.01):
        self.default_risk_pct = default_risk_pct

    def kelly_fraction(self, win_rate: float, avg_win: float, avg_loss: float) -> float:
        if avg_loss <= 0:
            return 0.0
        b = avg_win / avg_loss
        p = win_rate
        q = 1 - p
        if b <= 0:
            return 0.0
        f = (b * p - q) / b
        return max(0.0, min(0.25, f))

    def size_position(
        self,
        portfolio_value: float,
        entry_price: float,
        target_price: float,
        stop_loss: float,
        confidence_score: float,
        backtest_win_rate: float = 0.5,
        avg_win: float = 2.0,
        avg_loss: float = 1.0,
    ) -> PositionSizingResult:
        risk_per_trade = portfolio_value * self.default_risk_pct
        risk_per_share = abs(entry_price - stop_loss)
        if risk_per_share <= 0 or entry_price <= 0:
            return PositionSizingResult(0, 0.0, 0.0, 0.0, 0.0)

        fixed_fractional_shares = int(risk_per_trade / risk_per_share)
        kelly = self.kelly_fraction(backtest_win_rate, avg_win=avg_win, avg_loss=avg_loss)
        kelly_shares = int((portfolio_value * kelly) / entry_price)
        recommended = max(0, min(fixed_fractional_shares, kelly_shares if kelly_shares > 0 else fixed_fractional_shares))
        position_value = recommended * entry_price
        reward = abs(target_price - entry_price)
        reward_risk_ratio = reward / risk_per_share if risk_per_share else 0.0
        estimated_success = max(0.0, min(100.0, ((backtest_win_rate + confidence_score) / 2.0) * 100))

        return PositionSizingResult(
            recommended_shares=recommended,
            position_value=position_value,
            risk_amount=recommended * risk_per_share,
            reward_risk_ratio=reward_risk_ratio,
            estimated_success_pct=estimated_success,
        )
