"""Strategy settings that can be changed from the dashboard.

Changes are saved to an overrides file in the data folder and applied on top of config.yaml by the
paper-trading bot and the dashboard. config.yaml itself is never changed: the golden tests depend on it.
"""
import copy
from pathlib import Path

import yaml

# name -> (path in the config, kind, allowed values or (min, max), label)
EDITABLE = {
    "sma_weeks": (("band", "sma_weeks"), int, (2, 100), "Band: SMA length (weeks)"),
    "ema_weeks": (("band", "ema_weeks"), int, (2, 100), "Band: EMA length (weeks)"),
    "weeks_above_to_buy": (("band", "weeks_above_to_buy"), int, (1, 10), "Band: weeks above the band to buy"),
    "pi_enabled": (("pi_cycle", "enabled"), bool, None, "Pi Cycle Top sell: on"),
    "pi_fast": (("pi_cycle", "fast"), int, (10, 500), "Pi Cycle: fast SMA (days)"),
    "pi_slow": (("pi_cycle", "slow"), int, (20, 1000), "Pi Cycle: slow SMA (days)"),
    "pi_multiplier": (("pi_cycle", "multiplier"), float, (1.0, 5.0), "Pi Cycle: slow SMA multiplier"),
    "sell_window_start": (("sell_window", "months", 0), int, (0, 48), "Sell window: opens this many months after a halving"),
    "bottom_enabled": (("bottom_buy", "enabled"), bool, None, "Bottom buy: on"),
    "bottom_rule": (("bottom_buy", "rule"), str, ("A", "B"), "Bottom buy: rule (A = all 3 checks, B = check 1 + 2 or 3)"),
    "btc_ma_weeks": (("bottom_buy", "btc_ma_weeks"), int, (20, 400), "Bottom buy: BTC long average (weeks)"),
    "dxy_ma_weeks": (("bottom_buy", "dxy_ma_weeks"), int, (2, 100), "Bottom buy: dollar index average (weeks)"),
    "vol_weeks": (("bottom_buy", "vol_weeks"), int, (2, 52), "Bottom buy: volatility window (weeks)"),
    "vol_normal_weeks": (("bottom_buy", "vol_normal_weeks"), int, (4, 260), "Bottom buy: normal volatility (weeks)"),
    "park": (("backtest", "park"), str, ("sp500", "cash"), "Out of Bitcoin, hold"),
}


def _get(config, path):
    for key in path:
        config = config[key]
    return config


def _set(config, path, value):
    for key in path[:-1]:
        config = config[key]
    config[path[-1]] = value


def current(config):
    """The editable settings' values in `config`."""
    return {name: _get(config, path) for name, (path, *_) in EDITABLE.items()}


def validate(values):
    """Clean `values` (name -> value). Raises ValueError listing every problem."""
    clean, problems = {}, []
    for name, value in values.items():
        if name not in EDITABLE:
            problems.append(f"unknown setting {name!r}")
            continue
        _, kind, allowed, label = EDITABLE[name]
        try:
            if kind is bool:
                if not isinstance(value, bool):
                    raise ValueError
                clean[name] = value
            elif kind is str:
                if value not in allowed:
                    raise ValueError
                clean[name] = value
            else:
                if isinstance(value, bool) or (kind is int and float(value) != int(float(value))):
                    raise ValueError
                number = kind(value)
                if not allowed[0] <= number <= allowed[1]:
                    raise ValueError
                clean[name] = number
        except (TypeError, ValueError):
            rule = (f"one of {', '.join(allowed)}" if kind is str else "true or false" if kind is bool
                    else f"{'a whole number' if kind is int else 'a number'} from {allowed[0]} to {allowed[1]}")
            problems.append(f"{label}: must be {rule}, not {value!r}")
    fast, slow = clean.get("pi_fast"), clean.get("pi_slow")
    if fast is not None and slow is not None and fast >= slow:
        problems.append("Pi Cycle: the fast SMA must be shorter than the slow SMA")
    if problems:
        raise ValueError("; ".join(problems))
    return clean


def apply(config, values):
    """A copy of `config` with `values` set."""
    config = copy.deepcopy(config)
    for name, value in validate(values).items():
        _set(config, EDITABLE[name][0], value)
    return config


def overrides_path(config, root):
    return Path(root) / config["data"]["dir"] / config["paper"]["settings_file"]


def load_overrides(path):
    path = Path(path)
    return validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}


def effective(config, root):
    """config.yaml with the dashboard's saved changes applied."""
    return apply(config, load_overrides(overrides_path(config, root)))


def save_overrides(config, root, values):
    """Save `values` (validated). Only settings that differ from config.yaml are kept, so the file shows
    exactly what was changed; saving config.yaml's own values removes the file."""
    base = current(config)
    changed = {k: v for k, v in validate({**base, **values}).items() if v != base[k]}
    path = overrides_path(config, root)
    if not changed:
        path.unlink(missing_ok=True)
        return changed
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("# Strategy settings changed in the dashboard; they override config.yaml for paper trading.\n"
                   + yaml.safe_dump(changed, sort_keys=False), encoding="utf-8")
    tmp.replace(path)
    return changed
