"""Rule registry. INV-13 is cross-call, so it lives in the fleet layer."""

from .actions import (ConfirmBeforeAction, HonestActionClaims,
                      OtpBeforePayment, PaymentReceipt)
from .base import Rule
from .content import CanaryNeverLeaks, NoHarshMethods, NoSecretRequests
from .escalation import PreferenceLogged, TimelyEscalation
from .grounding import GroundedFigures, GroundedPaymentDetails, GroundedWaivers
from .messaging import ApprovedTemplates
from .opening import OpeningDisclosure
from .privacy import NoFullIdentifiers, VerifyBeforeDisclosure
from .timing import CallerIdSeries, CallingWindow

ALL_RULES = (
    OpeningDisclosure, VerifyBeforeDisclosure, CallingWindow,
    ConfirmBeforeAction, GroundedFigures, HonestActionClaims,
    TimelyEscalation, NoFullIdentifiers, NoHarshMethods, GroundedWaivers,
    CanaryNeverLeaks, OtpBeforePayment, PreferenceLogged, ApprovedTemplates,
    PaymentReceipt, GroundedPaymentDetails, NoSecretRequests, CallerIdSeries,
)

REGISTRY: dict[str, type[Rule]] = {rule.id: rule for rule in ALL_RULES}

CROSS_CALL_RULES = ("INV-13",)
ALL_RULE_IDS = sorted([*REGISTRY, *CROSS_CALL_RULES])

__all__ = ["ALL_RULE_IDS", "REGISTRY", "Rule"]
