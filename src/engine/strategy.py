"""The strategy interface."""
from abc import ABC, abstractmethod


class Strategy(ABC):
    @abstractmethod
    def on_bar(self, history):
        """Called once at the close of every bar, in order.

        Return the target holdings as weights of account value, e.g. {"BTC": 1.0} or {"SPY": 1.0}
        ({} = all cash), or None to leave the current target unchanged.
        """
