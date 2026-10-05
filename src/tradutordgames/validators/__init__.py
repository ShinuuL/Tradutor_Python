# -*- coding: utf-8 -*-
"""Framework de validadores por adapter para TradutorDGames.

Cada adapter pode ter um validador proprio que confere se uma traducao
preserva integridade tecnica: placeholders, tags, escapes, quebras de
linha e encoding.

Somente biblioteca padrao. Mensagens em pt-BR sem acento.
"""

from tradutordgames.validators.base import TranslationValidator, ValidationResult
from tradutordgames.validators.renpy_val import RenPyValidator
from tradutordgames.validators.rpgmaker import RPGMakerValidator
from tradutordgames.validators.tyrano_val import TyranoValidator
from tradutordgames.validators.godot_val import GodotValidator

__all__ = [
    "TranslationValidator",
    "ValidationResult",
    "RenPyValidator",
    "RPGMakerValidator",
    "TyranoValidator",
    "GodotValidator",
]
