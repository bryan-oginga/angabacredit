from branch.models import Branch

MAIN_BRANCH_CODE = "MAIN"


def get_or_create_main_branch() -> Branch:
    """
    The organisation's Main Branch (code MAIN): the default branch for new
    records and the admin branch switcher, and the owner of any record with
    no branch. Created at provisioning for multi-branch tenants, and on first
    use (e.g. opening Branches) for tenants that existed before. Can be
    renamed, never deleted or deactivated.
    """
    branch, _ = Branch.objects.get_or_create(
        code=MAIN_BRANCH_CODE,
        defaults={"name": "Main Branch", "is_active": True},
    )
    return branch
