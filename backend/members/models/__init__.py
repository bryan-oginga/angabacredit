from .member import Member,generate_membership_number
from .member_access_channel import MemberAccessChannel, AccessChannel
from .member_collateral import CollateralPhoto, MemberCollateral
from .member_gaurantor import MemberGuarantor
from .member_next_of_kin import MemberNextOfKin
from .employment_information import EmploymentInfo
from .employer import Employer

# Every model in this package MUST be imported here. Django only registers a
# model — and therefore only discovers its reverse FK for delete-cascade
# purposes — once its module has actually been imported somewhere in the
# process. EmploymentInfo/MemberNextOfKin were missing from this list, so in
# any process where nothing else happened to import them first, deleting a
# Member raised a raw DB IntegrityError instead of cascading, because the
# delete collector didn't know that relation existed yet.
__all__ = [
    "Member", "generate_membership_number", "MemberAccessChannel", "AccessChannel",
    "CollateralPhoto", "MemberCollateral", "MemberGuarantor", "MemberNextOfKin", "EmploymentInfo", "Employer",
]