import axios from 'axios';
import { message } from 'antd';
import { storage } from '@/utils/storage';
import { useAuthStore } from '@/stores/authStore';

const request: any = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor
request.interceptors.request.use(
  (config: any) => {
    const token = storage.get('token');
    if (token?.access_token) {
      config.headers.Authorization = `Bearer ${token.access_token}`;
    }
    if (config.data instanceof FormData) {
      delete config.headers['Content-Type'];
    }
    return config;
  },
  (error: any) => {
    return Promise.reject(error);
  }
);

// Response interceptor
request.interceptors.response.use(
  (response: any) => {
    // 对于 blob 响应，直接返回原始数据
    if (response.config?.responseType === 'blob') {
      return response.data;
    }
    const data = response.data;
    if (data.code !== 200) {
      message.error(data.message || '请求失败');
      return Promise.reject(new Error(data.message));
    }
    return data.data;
  },
  (error: any) => {
    if (error.response?.status === 401) {
      message.error('登录已过期，请重新登录');
      useAuthStore.getState().logout();
      window.location.href = '/login';
    } else {
      message.error(error.response?.data?.message || '网络请求失败');
    }
    return Promise.reject(error);
  }
);

export default request;
