import type { Component } from 'vue'
import {
  Activity,

  Building2,
  FileText,
  Flag,
  Gauge,
  HardDrive,
  House,
  Image,
  LayoutDashboard,
  LayoutGrid,
  Library,
  ListChecks,
  Megaphone,
  MonitorSmartphone,
  NotebookPen,
  Server,
  Settings,
  SquareCode,
  Tag,
  Tags,
  Timer,
  Trophy,
  User,
  Users,
} from '@lucide/vue'

/** 路由 meta.icon（沿用旧命名）→ lucide 图标组件 */
const ICONS: Record<string, Component> = {
  HomeFilled: House,
  Home: Activity,
  Collection: Library,
  Document: FileText,
  Timer,
  Trophy,
  UserFilled: Users,
  Users,
  OfficeBuilding: Building2,
  Code: SquareCode,
  Plaza: LayoutGrid,
  Monitor: LayoutDashboard,
  Megaphone,
  User,
  Picture: Image,
  Aim: MonitorSmartphone,
  Setting: Settings,
  Settings,
  Odometer: Gauge,
  Server,
  HardDrive,
  Warning: Flag,
  PriceTag: Tag,
  Tag,
  Lock: Settings,
  Bookmark: NotebookPen,
  ListChecks,
  Tags,
}

export function resolveIcon(name?: string): Component | undefined {
  if (!name) return undefined
  return ICONS[name]
}
