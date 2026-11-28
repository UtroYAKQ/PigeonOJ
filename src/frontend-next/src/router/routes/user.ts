import type { RouteRecordRaw } from 'vue-router'

/**
 * 个人主页 / 用户设置路由（hidden：不在前台侧栏显示；入口在头像菜单）。
 * 扁平声明：/user 为个人主页，个人资料 / 安全设置 / 会话管理为同级设置子页。
 */
export const userRoutes: RouteRecordRaw[] = [
  {
    path: 'user',
    name: 'user-home',
    component: () => import('@/views/user/UserHomeView.vue'),
    meta: {
      title: '个人主页',
      titleKey: 'user.home',
      icon: 'Home',
      hidden: true,
      requiresAuth: true,
    },
  },
  {
    path: 'user/profile',
    name: 'user-profile',
    component: () => import('@/views/user/ProfileView.vue'),
    meta: {
      title: '个人资料',
      titleKey: 'user.profile',
      icon: 'User',
      hidden: true,
      requiresAuth: true,
      breadcrumbParent: { titleKey: 'user.home', path: '/user' },
    },
  },
  {
    path: 'user/security',
    name: 'user-security',
    component: () => import('@/views/user/SecurityView.vue'),
    meta: {
      title: '安全设置',
      titleKey: 'user.security',
      icon: 'Lock',
      hidden: true,
      requiresAuth: true,
      breadcrumbParent: { titleKey: 'user.home', path: '/user' },
    },
  },
  {
    path: 'user/sessions',
    name: 'user-sessions',
    component: () => import('@/views/user/SessionsView.vue'),
    meta: {
      title: '会话管理',
      titleKey: 'user.sessions',
      icon: 'Odometer',
      hidden: true,
      requiresAuth: true,
      breadcrumbParent: { titleKey: 'user.home', path: '/user' },
    },
  },
]