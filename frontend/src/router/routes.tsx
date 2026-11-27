import React, { lazy } from 'react';
import { Navigate } from 'react-router-dom';

const Login = lazy(() => import('@/pages/Login'));
const Dashboard = lazy(() => import('@/pages/Dashboard'));
const DocumentManage = lazy(() => import('@/pages/DocumentManage'));
const KnowledgeSearch = lazy(() => import('@/pages/KnowledgeSearch'));
const RAGChat = lazy(() => import('@/pages/RAGChat'));
const RAGEval = lazy(() => import('@/pages/RAGEval'));
const Wiki = lazy(() => import('@/pages/Wiki'));
const UserManage = lazy(() => import('@/pages/UserManage'));
const RoleManage = lazy(() => import('@/pages/RoleManage'));
const TestCaseManage = lazy(() => import('@/pages/TestCaseManage'));
const RuleTemplateManage = lazy(() => import('@/pages/RuleTemplateManage'));
const SkillManage = lazy(() => import('@/pages/SkillManage'));
const AuditLogManage = lazy(() => import('@/pages/AuditLogManage'));
const AutoTestManage = lazy(() => import('@/pages/AutoTestManage'));
const UITestManage = lazy(() => import('@/pages/UITestManage'));
const LoadTestPlanning = lazy(() => import('@/pages/LoadTestPlanning'));
const AutomationExecutionRecords = lazy(() => import('@/pages/AutomationExecutionRecords'));
const AutomationEnvironmentManage = lazy(() => import('@/pages/AutomationEnvironmentManage'));
const ModelConnectionManage = lazy(() => import('@/pages/ModelConnectionManage'));

export interface RouteConfig {
  path: string;
  element: React.ReactNode;
  title?: string;
  permission?: string | string[];
  children?: RouteConfig[];
}

export const publicRoutes: RouteConfig[] = [
  { path: '/login', element: <Login /> },
];

export const privateRoutes: RouteConfig[] = [
  { path: '/', element: <Navigate to="/dashboard" replace /> },
  {
    path: '/dashboard',
    element: <Dashboard />,
    title: '系统看板',
    permission: 'dashboard:view',
  },
  {
    path: '/knowledge/documents',
    element: <DocumentManage />,
    title: '文档管理',
    permission: 'document:view',
  },
  {
    path: '/knowledge/search',
    element: <KnowledgeSearch />,
    title: '智能检索',
    permission: 'knowledge:view',
  },
  {
    path: '/knowledge/chat',
    element: <RAGChat />,
    title: '智能对话',
    permission: 'knowledge:chat',
  },
  {
    path: '/knowledge/eval',
    element: <RAGEval />,
    title: 'RAG 评估',
    permission: 'knowledge:eval',
  },
  {
    path: '/knowledge/wiki',
    element: <Wiki />,
    title: 'Wiki',
    permission: 'document:view',
  },
  {
    path: '/testcases',
    element: <Navigate to="/testcases/list" replace />,
    title: '慧测中心',
    permission: 'testcase:view',
  },
  {
    path: '/testcases/list',
    element: <TestCaseManage />,
    title: '测试用例生成',
    permission: 'testcase:view',
  },
  {
    path: '/testcases/rule-templates',
    element: <RuleTemplateManage />,
    title: '规则模板管理',
    permission: 'testcase:view',
  },
  {
    path: '/testcases/skills',
    element: <SkillManage />,
    title: '测试技能管理',
    permission: 'testcase:view',
  },
  {
    path: '/system/users',
    element: <UserManage />,
    title: '用户管理',
    permission: 'user:view',
  },
  {
    path: '/system/roles',
    element: <RoleManage />,
    title: '角色权限',
    permission: 'role:view',
  },
  {
    path: '/system/audit-logs',
    element: <AuditLogManage />,
    title: '审计日志',
    permission: 'audit:view',
  },
  {
    path: '/auto-test',
    element: <Navigate to="/auto-test/projects" replace />,
    title: '自动化测试',
    permission: 'auto_test:view',
  },
  {
    path: '/auto-test/projects',
    element: <AutoTestManage />,
    title: '接口自动化',
    permission: 'auto_test:view',
  },
  {
    path: '/auto-test/ui',
    element: <UITestManage />,
    title: 'UI 自动化',
    permission: 'ui_test:view',
  },
  {
    path: '/auto-test/load',
    element: <LoadTestPlanning />,
    title: '压力测试',
    permission: 'auto_test:view',
  },
  {
    path: '/auto-test/executions',
    element: <AutomationExecutionRecords />,
    title: '执行记录',
    permission: ['auto_test:view', 'ui_test:view'],
  },
  {
    path: '/auto-test/environments',
    element: <AutomationEnvironmentManage />,
    title: '环境配置',
    permission: 'ui_test:environment_manage',
  },
  {
    path: '/settings/models',
    element: React.createElement(ModelConnectionManage),
    title: '生成模型',
    permission: 'testcase:create',
  },
  {
    path: '/auto-test/reports',
    element: <Navigate to="/auto-test/projects" replace />,
    permission: 'auto_test:view',
  },
];
