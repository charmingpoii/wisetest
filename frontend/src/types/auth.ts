export interface User {
  id: number;
  username: string;
  email: string | null;
  full_name: string | null;
  role_id: number | null;
  is_active: boolean;
  is_superuser: boolean;
  last_login: string | null;
  created_at: string;
  updated_at: string;
  role?: Role | null;
}

export interface Role {
  id: number;
  name: string;
  description: string | null;
  is_system: boolean;
  permissions: Permission[];
}

export interface Permission {
  id: number;
  code: string;
  name: string;
  action: string;
  menu_id: number | null;
}

export interface Token {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface LoginForm {
  username: string;
  password: string;
}

export interface ApiResponse<T = any> {
  code: number;
  message?: string;
  data: T;
}
