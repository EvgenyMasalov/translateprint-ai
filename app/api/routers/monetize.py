from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db_session import get_db
from app.core.logging import log
from app.models.database_models import Donation, User
from app.models.schemas import DONATION_GOAL_USD, DONATION_TIERS, DonationCreate

router = APIRouter()

# Поддержка проекта в тестовом режиме: платёжного провайдера нет, деньги не
# списываются. Записывается только факт вклада (status="test"), чтобы прогресс
# кампании был настоящим на сервере, а не подделкой в localStorage.


def _summary(db: Session) -> dict:
    raised = db.query(func.coalesce(func.sum(Donation.amount_usd), 0)).scalar() or 0
    backers = db.query(func.count(Donation.id)).scalar() or 0
    raised = int(raised)
    percent = min(round(raised / DONATION_GOAL_USD * 100, 1), 100.0) if DONATION_GOAL_USD else 0.0
    return {
        "raised_usd": raised,
        "goal_usd": DONATION_GOAL_USD,
        "percent": percent,
        "backers": int(backers),
        "test_mode": True,
    }


@router.get("/monetize/donations/summary")
async def donation_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Сколько собрано и сколько осталось до цели — для прогресс-бара."""
    return _summary(db)


@router.post("/monetize/donations", status_code=status.HTTP_201_CREATED)
async def create_donation(
    req: DonationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Записывает вклад и возвращает обновлённый прогресс кампании."""
    amount = req.amount_usd if req.amount_usd is not None else DONATION_TIERS[req.tier]

    donation = Donation(
        user_id=current_user.id,
        tier=req.tier,
        amount_usd=amount,
        status="test",
    )
    db.add(donation)
    # Уровень поддержки в профиле — по выбранному тарифу.
    current_user.contribution_level = req.tier

    try:
        db.commit()
    except Exception:
        db.rollback()
        log.exception("donation.save_failed user_id=%s tier=%s", current_user.id, req.tier)
        raise HTTPException(status_code=500, detail="Не удалось записать вклад") from None

    db.refresh(donation)
    log.info("donation.created user_id=%s tier=%s amount_usd=%d", current_user.id, req.tier, amount)

    return {
        "donation": {
            "id": donation.id,
            "tier": donation.tier,
            "amount_usd": donation.amount_usd,
            "status": donation.status,
            "created_at": donation.created_at.isoformat() if donation.created_at else None,
        },
        "summary": _summary(db),
    }
