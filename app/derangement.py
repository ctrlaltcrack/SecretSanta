import secrets
from typing import Dict, Iterable, List, Optional, Set, Tuple


class DrawImpossibleError(ValueError):
    """Raised when no valid Secret Santa assignment exists under the given exclusions."""


def _has_perfect_matching(
    unassigned_givers: List[int],
    available_receivers: Set[int],
    allowed_map: Dict[int, List[int]],
) -> bool:
    """Checks via augmenting paths (Kuhn's algorithm) whether remaining givers can all be matched."""
    match_receiver_to_giver: Dict[int, int] = {}

    def dfs(giver: int, visited: Set[int]) -> bool:
        for receiver in allowed_map[giver]:
            if receiver not in available_receivers or receiver in visited:
                continue
            visited.add(receiver)
            if receiver not in match_receiver_to_giver or dfs(match_receiver_to_giver[receiver], visited):
                match_receiver_to_giver[receiver] = giver
                return True
        return False

    for g in unassigned_givers:
        if not dfs(g, set()):
            return False
    return True


def solve_secret_santa_draw(
    participant_ids: List[int],
    exclusions: Iterable[Tuple[int, int]] = (),
) -> Dict[int, int]:
    """
    Computes a randomized valid Secret Santa derangement mapping `giver_id -> receiver_id`
    such that:
      - Every participating member gives to exactly 1 participating member
      - Every participating member receives from exactly 1 participating member
      - Nobody draws themselves (`giver_id != receiver_id`)
      - All `(giver_id, excluded_receiver_id)` exclusions are respected

    Uses cryptographically strong randomness (`secrets.SystemRandom`) combined with
    Minimum Remaining Values (MRV) ordering and bipartite matching forward-checking
    so valid assignments are found instantaneously and impossible exclusion sets fail fast.
    """
    unique_ids = list(dict.fromkeys(participant_ids))
    n = len(unique_ids)
    if n < 2:
        raise DrawImpossibleError("At least 2 participating members are required to draw names.")

    excl_set: Set[Tuple[int, int]] = {(int(g), int(r)) for g, r in exclusions}
    rng = secrets.SystemRandom()

    allowed_map: Dict[int, List[int]] = {}
    for giver in unique_ids:
        candidates = [r for r in unique_ids if r != giver and (giver, r) not in excl_set]
        if not candidates:
            raise DrawImpossibleError(
                f"Member #{giver} has no valid recipients left after applying exclusions."
            )
        rng.shuffle(candidates)
        allowed_map[giver] = candidates

    all_receivers = set(unique_ids)
    if not _has_perfect_matching(unique_ids, all_receivers, allowed_map):
        raise DrawImpossibleError(
            "These exclusions make a complete Secret Santa draw impossible. Please relax one or more exclusions."
        )

    assignment: Dict[int, int] = {}
    remaining_givers = list(unique_ids)
    rng.shuffle(remaining_givers)

    def backtrack(unassigned: List[int], available: Set[int]) -> bool:
        if not unassigned:
            return True

        # Pick giver with fewest currently available valid choices (MRV heuristic)
        unassigned.sort(key=lambda g: sum(1 for r in allowed_map[g] if r in available))
        giver = unassigned[0]
        rest = unassigned[1:]

        candidates = [r for r in allowed_map[giver] if r in available]
        rng.shuffle(candidates)

        for receiver in candidates:
            next_available = available - {receiver}
            if _has_perfect_matching(rest, next_available, allowed_map):
                assignment[giver] = receiver
                if backtrack(list(rest), next_available):
                    return True
                del assignment[giver]

        return False

    if not backtrack(remaining_givers, all_receivers):
        raise DrawImpossibleError("Could not find a valid draw for the given exclusions.")

    return assignment


def validate_exclusions_by_index(
    num_participants: int,
    exclusion_pairs: Iterable[Tuple[int, int]],
) -> Tuple[bool, Optional[str]]:
    """Validates exclusions during the wizard before participants are persisted to DB."""
    ids = list(range(num_participants))
    try:
        solve_secret_santa_draw(ids, exclusion_pairs)
        return True, None
    except DrawImpossibleError as exc:
        return False, str(exc)
