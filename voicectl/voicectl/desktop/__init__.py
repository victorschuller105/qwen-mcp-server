"""Schnittstelle zum Betriebssystem. Nur dieses Paket spricht mit Windows."""


class ActionError(Exception):
    """Fehlgeschlagene Aktion mit einer Meldung für den Nutzer."""


class NeedsConfirmation(Exception):
    """Eine Aktion stellt erst bei der Ausführung fest, dass sie kritisch ist."""

    def __init__(self, question: str):
        super().__init__(question)
        self.question = question
