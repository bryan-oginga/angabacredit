
export const ROLES = {
  BUSINESS_ADMIN: 'business_admin',
  CREDIT_ADMIN: 'credit_admin',
  BRANCH_MANAGER: 'branch_manager',
  LOAN_OFFICER: 'loan_officer',
  AGENT: 'agent',
  AUDITOR: 'auditor',
  INVESTOR: 'investor',
  MEMBER: 'member'
};

export const ROLE_HIERARCHY = {
  business_admin: 5,
  credit_admin: 4,
  branch_manager: 4,
  loan_officer: 3,
  agent: 2,
  auditor: 2,
  investor: 1,
  member: 0
};

export const ROLE_LABELS = {
  business_admin: 'Business Admin',
  credit_admin: 'Credit Admin',
  branch_manager: 'Branch Manager',
  loan_officer: 'Loan Officer',
  agent: 'Field Agent',
  auditor: 'Auditor',
  investor: 'Shareholder',
  member: 'Client'
};

// Check if role is staff (not member/investor)
export const isStaffRole = (role) => {
  return ['business_admin', 'credit_admin', 'branch_manager', 'loan_officer', 'agent', 'auditor'].includes(role);
};

// Check if role is member
export const isMemberRole = (role) => {
  return role === 'member';
};

// Angaba: a shareholder (role "investor") uses the shareholders' portal only.
export const isShareholderRole = (role) => role === 'investor';

// Where someone lands after logging in.
export const homePath = (role) => {
  if (isMemberRole(role)) return '/member/dashboard';
  if (isShareholderRole(role)) return '/shareholder/dashboard';
  return '/dashboard';
};

// Compare role hierarchy
export const hasMinimumRole = (userRole, minimumRole) => {
  return ROLE_HIERARCHY[userRole] >= ROLE_HIERARCHY[minimumRole];
};