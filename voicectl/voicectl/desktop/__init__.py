"""Schnittstelle zum Betriebssystem. Nur dieses Paket spricht mit Windows."""


class ActionError(Exception):
    """Fehlgeschlagene Aktion mit einer Meldung für den Nutzer."""


class NeedsConfirmation(Exception):
    """Eine Aktion stellt erst bei der Ausführung fest, dass sie kritisch ist."""

    def __init__(self, question: str):
        super().__init__(question)
        self.question = question


def init_com() -> None:
    """COM im aktuellen Thread als MTA starten, wie es für UI Automation empfohlen ist.

    comtypes initialisiert beim ersten Import selbst und liest dafür sys.coinit_flags. Ohne diese
    Vorgabe wäre der Thread danach auf STA festgelegt und ließe sich nicht mehr umstellen.
    """
    import sys

    sys.coinit_flags = 0  # COINIT_MULTITHREADED
    import comtypes

    comtypes.CoInitializeEx(0)
