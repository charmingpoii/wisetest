import request from './request';
import { LoginForm, User } from '@/types/auth';

export const login = (data: LoginForm) =>
  request.post('/auth/login', data);

export const register = (data: LoginForm) =>
  request.post('/auth/register', data);

export const getMe = (): Promise<User> =>
  request.get('/auth/me');

export const getUserMenus = () =>
  request.get('/auth/menus');
