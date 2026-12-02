"""Algorithme de répartition des invités (sans dépendance à Odoo, donc testable seul)."""

MODES = ('together', 'mix', 'free')


def _counts(groups):
    """Accepte un ensemble de groupes ou un dict {groupe: nombre}."""
    if isinstance(groups, dict):
        return dict(groups)
    return {key: 1 for key in (groups or ())}


def plan_assignment(guests, tables, mode='together', priority=None):
    """Propose une table pour chaque invité non placé.

    :param guests: liste de ``{'id': int, 'group': clé de groupe ou None}``
                   (uniquement les invités sans table).
    :param tables: liste de ``{'id': int, 'free': places libres,
                   'groups': groupes déjà présents (ensemble ou dict de comptes)}``,
                   **dans l'ordre « devant d'abord »** (la table la plus proche de la
                   scène en premier).
    :param mode: ``'together'`` garde chaque groupe ensemble, ``'mix'`` répartit les
                 groupes sur toutes les tables, ``'free'`` remplit simplement dans l'ordre.
    :param priority: clé d'un groupe à placer devant (sur les premières tables).
    :return: ``(assignment, unplaced)`` : ``{id_invité: id_table}`` et la liste des
             invités qui n'ont pas trouvé de place.
    """
    if mode not in MODES:
        mode = 'together'
    free = {t['id']: max(int(t['free']), 0) for t in tables}
    present = {t['id']: _counts(t.get('groups')) for t in tables}
    order = [t['id'] for t in tables]
    rank = {tid: i for i, tid in enumerate(order)}

    assignment = {}
    unplaced = []

    def put(guest_ids, tid, key):
        for gid in guest_ids:
            assignment[gid] = tid
        free[tid] -= len(guest_ids)
        present[tid][key] = present[tid].get(key, 0) + len(guest_ids)

    def place_front(key, ids):
        """Groupe prioritaire : ensemble si possible, sinon en partant du devant."""
        fits = [tid for tid in order if free[tid] >= len(ids)]
        if fits:
            put(ids, fits[0], key)
            return
        remaining = list(ids)
        for tid in order:
            if not remaining:
                break
            take = min(free[tid], len(remaining))
            if take > 0:
                put(remaining[:take], tid, key)
                remaining = remaining[take:]
        unplaced.extend(remaining)

    blocks = {}
    for guest in guests:
        key = guest['group'] if guest.get('group') is not None else ('solo', guest['id'])
        blocks.setdefault(key, []).append(guest['id'])

    if priority is not None and priority in blocks:
        place_front(priority, blocks.pop(priority))

    if mode == 'free':
        remaining_ids = sorted(gid for ids in blocks.values() for gid in ids)
        for gid in remaining_ids:
            candidates = [tid for tid in order if free[tid] > 0]
            if not candidates:
                unplaced.append(gid)
                continue
            put([gid], candidates[0], None)
        return assignment, unplaced

    items = sorted(blocks.items(), key=lambda kv: (-len(kv[1]), str(kv[0])))

    if mode == 'mix':
        for key, ids in items:
            for gid in ids:
                candidates = [tid for tid in order if free[tid] > 0]
                if not candidates:
                    unplaced.append(gid)
                    continue
                # Le moins de membres du même groupe, puis la table la plus vide.
                tid = min(candidates, key=lambda t: (present[t].get(key, 0), -free[t], rank[t]))
                put([gid], tid, key)
        return assignment, unplaced

    for key, ids in items:
        size = len(ids)
        fits = [tid for tid in order if free[tid] >= size]
        if fits:
            same = [tid for tid in fits if key in present[tid]]
            pool = same or fits
            # La table la plus juste ; à égalité, plutôt une table sans autre groupe.
            tid = min(pool, key=lambda t: (free[t], len(present[t]), rank[t]))
            put(ids, tid, key)
            continue
        remaining = list(ids)
        while remaining:
            candidates = [tid for tid in order if free[tid] > 0]
            if not candidates:
                break
            same = [tid for tid in candidates if key in present[tid]]
            pool = same or candidates
            tid = max(pool, key=lambda t: (free[t], -rank[t]))
            take = min(free[tid], len(remaining))
            put(remaining[:take], tid, key)
            remaining = remaining[take:]
        unplaced.extend(remaining)
    return assignment, unplaced
