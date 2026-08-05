import request from './request';
import { LoginForm, User } from '@/types/auth';
import type { MenuItem } from '@/stores/menuStore';

export const login = (data: LoginForm) =>
  request.post('/auth/login', data);

export const register = (data: LoginForm) =>
  request.post('/auth/register', data);

export const getMe = (): Promise<User> =>
  request.get('/auth/me');

export const getUserMenus = (): Promise<MenuItem[]> =>
  request.get('/auth/menus');
