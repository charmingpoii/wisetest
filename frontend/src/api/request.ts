import axios, {
  AxiosError,
  AxiosInstance,
  AxiosRequestConfig,
  AxiosResponse,
  InternalAxiosRequestConfig,
} from 'axios';
import { message } from 'antd';
import { storage } from '@/utils/storage';
import { useAuthStore } from '@/stores/authStore';

interface ApiResponse<T = unknown> {
  code: number;
  message?: string;
  data: T;
}

interface StoredToken {
  access_token?: string;
}

type ApiClient = Omit<AxiosInstance, 'get' | 'post' | 'put' | 'patch' | 'delete'> & {
  get<T = any>(url: string, config?: AxiosRequestConfig): Promise<T>;
  post<T = any>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T>;
  put<T = any>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T>;
  patch<T = any>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T>;
  delete<T = any>(url: string, config?: AxiosRequestConfig): Promise<T>;
};

const request = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

request.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = storage.get('token') as StoredToken | null;
    if (token?.access_token) {
      config.headers.Authorization = `Bearer ${token.access_token}`;
    }
    if (config.data instanceof FormData) {
      delete (config.headers as Record<string, string>)['Content-Type'];
    }
    return config;
  },
  (error: AxiosError) => Promise.reject(error)
);

const handleResponse = (response: AxiosResponse<ApiResponse>) => {
  if (response.config?.responseType === 'blob') {
    return response.data;
  }
  const data = response.data;
  if (data.code !== 200) {
    message.error(data.message || '请求失败');
    return Promise.reject(new Error(data.message || '请求失败'));
  }
  return data.data;
};

const handleResponseError = (error: AxiosError<{ message?: string; detail?: unknown }>) => {
  if (error.response?.status === 401) {
    message.error('登录已过期，请重新登录');
    useAuthStore.getState().logout();
    window.location.href = '/login';
  } else {
    const detail = error.response?.data?.detail;
    message.error(error.response?.data?.message || (typeof detail === 'string' ? detail : '网络请求失败'));
  }
  return Promise.reject(error);
};

request.interceptors.response.use(
  handleResponse as never,
  handleResponseError as never
);

export default request as ApiClient;
