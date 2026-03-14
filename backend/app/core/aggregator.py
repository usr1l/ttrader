from collections import defaultdict

from app.models.schemas import AggregatedSignal, SignalBase


class SignalAggregator:
    def aggregate(self, ticker: str, signals: list[SignalBase], strategy_weights: dict[str, float]) -> AggregatedSignal:
        if not signals:
            return AggregatedSignal(
                ticker=ticker.upper(),
                direction="NEUTRAL",
                overall_score=0.0,
                recommendation="HOLD",
                contributing_signals=[],
                estimated_success_pct=0.0,
                suggested_lot_size=0,
            )

        grouped: dict[str, list[SignalBase]] = defaultdict(list)
        for signal in signals:
            grouped[signal.direction].append(signal)

        best_direction = max(
            grouped.keys(),
            key=lambda direction: sum(
                signal.confidence * strategy_weights.get(signal.strategy_name, 1.0)
                for signal in grouped[direction]
            ),
        )
        chosen = grouped[best_direction]
        weighted_sum = sum(signal.confidence * strategy_weights.get(signal.strategy_name, 1.0) for signal in chosen)
        total_weight = sum(strategy_weights.get(signal.strategy_name, 1.0) for signal in chosen) or 1.0
        overall_score = min(1.0, weighted_sum / total_weight)

        if best_direction == "LONG":
            recommendation = "STRONG_BUY" if overall_score >= 0.8 else "BUY"
        elif best_direction == "SHORT":
            recommendation = "STRONG_SELL" if overall_score >= 0.8 else "SELL"
        else:
            recommendation = "HOLD"

        return AggregatedSignal(
            ticker=ticker.upper(),
            direction=best_direction,  # type: ignore[arg-type]
            overall_score=overall_score,
            recommendation=recommendation,  # type: ignore[arg-type]
            contributing_signals=chosen,
            estimated_success_pct=overall_score * 100.0,
            suggested_lot_size=0,
        )
