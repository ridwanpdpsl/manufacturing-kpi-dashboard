
# ==========================================
# SHARED CATEGORY SERVICE
# PDP SOLO - Database V1.2
# ==========================================


def clean_text(value):

    if value is None:
        return ""

    return str(value).strip()


def is_valid_status(row):

    return clean_text(
        row.get("status")
    ).upper() in ("ACTIVE", "DRAFT")


# ==========================================
# MASTER VALIDATION
# ==========================================

def require_master(masters, key):

    rows = masters.get(key)

    if not isinstance(rows, list) or not rows:

        raise ValueError(
            f"Missing or empty master data: {key}"
        )

    return rows


def build_unique_index(rows, field):

    index = {}

    for row in rows:

        value = clean_text(row.get(field))

        if not value:

            raise ValueError(
                f"Empty master field: {field}"
            )

        if value in index:

            raise ValueError(
                f"Duplicate {field}: {value}"
            )

        index[value] = row

    return index


# ==========================================
# MACHINE GROUP
# ==========================================

def get_machine_group(masters, machine_id):

    machine_id = clean_text(machine_id)

    machines = build_unique_index(
        require_master(masters, "machines"),
        "machine_id"
    )

    groups = build_unique_index(
        require_master(masters, "machine_groups"),
        "machine_group"
    )

    machine = machines.get(machine_id)

    if machine is None or not is_valid_status(machine):

        raise ValueError(
            f"Invalid machine: {machine_id}"
        )

    group_id = clean_text(
        machine.get("machine_group")
    )

    group = groups.get(group_id)

    if group is None or not is_valid_status(group):

        raise ValueError(
            f"Invalid machine group: {group_id}"
        )

    return dict(group)


# ==========================================
# SHARED REJECT CATEGORIES
# ==========================================

def get_shared_reject_categories(
    masters,
    machine_id
):

    group = get_machine_group(
        masters,
        machine_id
    )

    group_id = clean_text(
        group.get("machine_group")
    )

    shared_index = build_unique_index(
        require_master(masters, "reject_groups"),
        "reject_group_id"
    )

    categories = []
    used_names = set()

    for row in shared_index.values():

        if not is_valid_status(row):
            continue

        if clean_text(
            row.get("machine_group")
        ) != group_id:
            continue

        reject_name = clean_text(
            row.get("reject_name")
        )

        if not reject_name:

            raise ValueError(
                f"Empty reject name in {group_id}"
            )

        name_key = reject_name.casefold()

        if name_key in used_names:

            raise ValueError(
                f"Duplicate shared reject name: "
                f"{reject_name}"
            )

        used_names.add(name_key)

        categories.append(dict(row))

    if not categories:

        raise ValueError(
            f"No shared reject categories for "
            f"{group_id}"
        )

    return categories


# ==========================================
# MACHINE-SPECIFIC REJECT MAPPING
# ==========================================

def get_machine_reject_categories(
    masters,
    machine_id
):

    machine_id = clean_text(machine_id)

    shared_categories = (
        get_shared_reject_categories(
            masters,
            machine_id
        )
    )

    shared_index = build_unique_index(
        shared_categories,
        "reject_group_id"
    )

    reject_index = build_unique_index(
        require_master(masters, "rejects"),
        "reject_id"
    )

    result = []
    used_group_ids = set()

    for row in reject_index.values():

        if not is_valid_status(row):
            continue

        if clean_text(
            row.get("machine_id")
        ) != machine_id:
            continue

        reject_id = clean_text(
            row.get("reject_id")
        )

        reject_group_id = clean_text(
            row.get("reject_group_id")
        )

        shared = shared_index.get(
            reject_group_id
        )

        if shared is None:

            raise ValueError(
                f"Invalid reject group mapping: "
                f"{reject_id} -> {reject_group_id}"
            )

        if reject_group_id in used_group_ids:

            raise ValueError(
                f"Duplicate reject group mapping "
                f"for {machine_id}: "
                f"{reject_group_id}"
            )

        reject_name = clean_text(
            row.get("reject_name")
        )

        shared_name = clean_text(
            shared.get("reject_name")
        )

        if reject_name != shared_name:

            raise ValueError(
                f"Reject name mismatch: "
                f"{reject_id}"
            )

        used_group_ids.add(
            reject_group_id
        )

        category = dict(row)

        category.update({
            "reject_id": reject_id,
            "machine_id": machine_id,
            "machine_group": clean_text(
                shared.get("machine_group")
            ),
            "reject_group_id": reject_group_id,
            "reject_name": shared_name,
            "display_label": (
                f"{reject_id} - {shared_name}"
            )
        })

        result.append(category)

    # Every active shared category must have
    # exactly one mapping for this machine.

    missing_groups = (
        set(shared_index) - used_group_ids
    )

    if missing_groups:

        raise ValueError(
            f"Incomplete reject mapping for "
            f"{machine_id}: "
            f"{', '.join(sorted(missing_groups))}"
        )

    return result


# ==========================================
# REJECT ID RESOLVER
# ==========================================

def resolve_reject_id(
    masters,
    machine_id,
    reject_group_id
):

    reject_group_id = clean_text(
        reject_group_id
    )

    categories = get_machine_reject_categories(
        masters,
        machine_id
    )

    matches = [
        row for row in categories
        if row["reject_group_id"]
        == reject_group_id
    ]

    if len(matches) != 1:

        raise ValueError(
            f"Missing or duplicate reject mapping: "
            f"{machine_id} / {reject_group_id}"
        )

    return matches[0]["reject_id"]


# ==========================================
# GLOBAL HO LOSS CATEGORIES
# ==========================================

def get_global_loss_categories(
    masters,
    time_class
):

    time_class = clean_text(
        time_class
    ).upper()

    if time_class not in (
        "PLANNED",
        "UNPLANNED"
    ):

        raise ValueError(
            f"Invalid loss classification: "
            f"{time_class}"
        )

    loss_index = build_unique_index(
        require_master(masters, "losses"),
        "loss_id"
    )

    result = []

    for row in loss_index.values():

        if not is_valid_status(row):
            continue

        if clean_text(
            row.get("source_system")
        ).upper() != "HO":
            continue

        classification = clean_text(
            row.get("ho_time_class")
        ).upper()

        if classification not in (
            "PLANNED",
            "UNPLANNED"
        ):

            raise ValueError(
                f"Invalid HO loss classification: "
                f"{row.get('loss_id')}"
            )

        if classification != time_class:
            continue

        loss_id = clean_text(
            row.get("loss_id")
        )

        loss_name = clean_text(
            row.get("ho_category")
        )

        if not loss_name:

            raise ValueError(
                f"Empty HO loss name: {loss_id}"
            )

        category = dict(row)

        category.update({
            "loss_id": loss_id,
            "ho_category": loss_name,
            "ho_time_class": classification,
            "display_label": (
                f"{loss_id} - {loss_name}"
            )
        })

        result.append(category)

    if not result:

        raise ValueError(
            f"No HO loss categories for "
            f"{time_class}"
        )

    return result


# ==========================================
# DROPDOWN OPTIONS
# ==========================================

def get_reject_options(masters, machine_id):

    categories = get_machine_reject_categories(
        masters,
        machine_id
    )

    return {
        row["reject_id"]: row["display_label"]
        for row in categories
    }


def get_loss_options(masters, time_class):

    categories = get_global_loss_categories(
        masters,
        time_class
    )

    return {
        row["loss_id"]: row["display_label"]
        for row in categories
    }
