"""XP, levels, day streaks and the daily challenge. Local to the player's profile; never written to logs."""
import datetime
import hashlib

LEVEL_NAMES = ("Rookie", "Recruit", "Marksman", "Sharpshooter", "Operator", "Ace", "Legend")


def xp_needed(level):
    """XP to go from `level` to `level + 1`."""
    return 150 + 50 * (level - 1)


def level_info(xp):
    """(level, xp into this level, xp needed for the next level, rank name)."""
    level, left = 1, max(0, int(xp))
    while left >= xp_needed(level):
        left -= xp_needed(level)
        level += 1
    return level, left, xp_needed(level), LEVEL_NAMES[min(len(LEVEL_NAMES) - 1, (level - 1) // 5)]


def xp_for_session(score, new_best=False, daily=False, completed=True):
    if not completed:
        return 0
    xp = 20 + min(300, int(max(0.0, score) * 0.03))
    if new_best:
        xp += 25
    if daily:
        xp += 50
    return xp


def today():
    return datetime.date.today().isoformat()


def update_streak(last_played, streak, today_str=None):
    """New (day_streak, last_played) after completing a session today."""
    today_str = today_str or today()
    if last_played == today_str:
        return max(1, streak), today_str
    try:
        gap = (datetime.date.fromisoformat(today_str) - datetime.date.fromisoformat(last_played)).days
    except (TypeError, ValueError):
        gap = None
    return (streak + 1 if gap == 1 else 1), today_str


def daily_drill(drill_ids, day=None):
    """The same drill for everyone on a given day."""
    day = day or today()
    ids = sorted(drill_ids)
    h = int(hashlib.sha256(day.encode()).hexdigest(), 16)
    return ids[h % len(ids)]


def apply_session(player, score, new_best, daily_id_done, today_str=None):
    """Update a player dict in place. Returns a summary dict for the results screen."""
    today_str = today_str or today()
    before = level_info(player.get("xp", 0))
    daily_bonus = bool(daily_id_done) and player.get("daily_done") != today_str
    gain = xp_for_session(score, new_best, daily_bonus)
    player["xp"] = player.get("xp", 0) + gain
    if daily_bonus:
        player["daily_done"] = today_str
    player["day_streak"], player["last_played"] = update_streak(player.get("last_played"), player.get("day_streak", 0),
                                                                today_str)
    after = level_info(player["xp"])
    return {"gain": gain, "level_before": before[0], "level_after": after[0], "leveled_up": after[0] > before[0],
            "daily_bonus": daily_bonus, "xp_into": after[1], "xp_needed": after[2], "rank": after[3],
            "day_streak": player["day_streak"]}
