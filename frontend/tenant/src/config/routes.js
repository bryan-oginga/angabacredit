
export const ROUTE_CONFIG = {
  // Auth routes (public)
  '/login': { requiresAuth: false },
  '/forgot-password': { requiresAuth: false },
  '/reset-password': { requiresAuth: false },
  
  // Staff routes
  'staff/dashboard': { requiresAuth: true, allowedRoles: ['business_admin', 'credit_admin', 'branch_manager', 'loan_officer', 'agent', 'auditor'] },
  '/members': { requiresAuth: true, allowedRoles: ['business_admin', 'credit_admin', 'branch_manager', 'loan_officer', 'agent', 'auditor'] },
  '/members/add': { requiresAuth: true, allowedRoles: ['business_admin', 'credit_admin', 'branch_manager', 'loan_officer', 'agent'] },
  '/staff': { requiresAuth: true, allowedRoles: ['business_admin'] },
  '/staff/add': { requiresAuth: true, allowedRoles: ['business_admin'] },
  '/branches': { requiresAuth: true, allowedRoles: ['business_admin'] },
  '/loans': { requiresAuth: true, allowedRoles: ['business_admin', 'credit_admin', 'branch_manager', 'loan_officer', 'auditor'] },
  '/finance': { requiresAuth: true, allowedRoles: ['business_admin', 'credit_admin', 'branch_manager', 'auditor'] },
  '/reports': { requiresAuth: true, allowedRoles: ['business_admin', 'credit_admin', 'branch_manager', 'auditor'] },
  '/settings': { requiresAuth: true, allowedRoles: ['business_admin'] },
  
  // Member routes
  '/member/dashboard': { requiresAuth: true, allowedRoles: ['member'] },
  '/member/loans': { requiresAuth: true, allowedRoles: ['member'] },
  '/member/statement': { requiresAuth: true, allowedRoles: ['member'] },
  '/member/profile': { requiresAuth: true, allowedRoles: ['member'] }
};