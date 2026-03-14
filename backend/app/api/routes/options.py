from fastapi import APIRouter, Query

from app.data.factory import get_data_provider
from app.models.schemas import OptionsChain

router = APIRouter()


@router.get("/{ticker}/expirations", response_model=list[str])
async def get_option_expirations(ticker: str) -> list[str]:
    provider = get_data_provider()
    return await provider.get_option_expirations(ticker)


@router.get("/{ticker}/chain", response_model=OptionsChain)
async def get_options_chain(ticker: str, expiration: str | None = Query(default=None)) -> OptionsChain:
    provider = get_data_provider()
    return await provider.get_options_chain(ticker, expiration=expiration)
