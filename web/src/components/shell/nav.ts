// Navigation of both dashboards. One list feeds the sidebar and the command palette.
import {
  Activity,
  BarChart3,
  Bot,
  Building2,
  CalendarDays,
  CreditCard,
  Eye,
  Flag,
  Gauge,
  Hash,
  Inbox,
  LayoutDashboard,
  Megaphone,
  Layers,
  Plug,
  Palette,
  PhoneCall,
  Radio,
  ReceiptText,
  ScrollText,
  Settings,
  Users,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

export type NavItem = { href: string; label: string; icon: LucideIcon; keywords?: string; permission?: string };
export type NavSection = { title?: string; items: NavItem[] };

export const ADMIN_NAV: NavSection[] = [
  {
    items: [
      { href: "/admin", label: "Overview", icon: LayoutDashboard },
      { href: "/admin/tenants", label: "Clients", icon: Building2, keywords: "tenants businesses" },
      { href: "/admin/numbers", label: "Phone numbers", icon: Hash, keywords: "sip exotel twilio" },
      { href: "/admin/live", label: "Live calls", icon: Radio, keywords: "monitor active" },
      { href: "/admin/demo-requests", label: "Demo requests", icon: Inbox, keywords: "leads sales website marketing" },
    ],
  },
  {
    title: "Platform",
    items: [
      { href: "/admin/templates", label: "Prompts & templates", icon: Layers, keywords: "base prompt industry" },
      { href: "/admin/plans", label: "Plans & limits", icon: ReceiptText, keywords: "pricing minutes" },
      { href: "/admin/usage", label: "Usage & costs", icon: Gauge, keywords: "margin statements billing" },
      { href: "/admin/health", label: "System health", icon: Activity, keywords: "latency errors queue" },
    ],
  },
  {
    title: "Admin",
    items: [
      { href: "/admin/settings", label: "Flags & settings", icon: Flag, keywords: "feature flags global" },
      { href: "/admin/audit", label: "Audit log", icon: ScrollText, keywords: "activity history" },
      { href: "/admin/team", label: "Team", icon: Users, keywords: "super admins support staff" },
      { href: "/admin/design-system", label: "Design system", icon: Palette, keywords: "components tokens gallery" },
    ],
  },
];

export const APP_NAV: NavSection[] = [
  {
    items: [
      { href: "/app", label: "Home", icon: LayoutDashboard, keywords: "overview today" },
      { href: "/app/calls", label: "Calls", icon: PhoneCall, keywords: "transcripts recordings" },
      { href: "/app/appointments", label: "Appointments", icon: CalendarDays, keywords: "bookings calendar" },
      { href: "/app/contacts", label: "Contacts", icon: UsersRound, keywords: "leads customers" },
      { href: "/app/analytics", label: "Analytics", icon: BarChart3, keywords: "reports peak hours" },
    ],
  },
  {
    title: "Agent",
    items: [
      { href: "/app/agent", label: "Agent settings", icon: Bot, keywords: "instructions prompt voice greeting" },
      { href: "/app/campaigns", label: "Campaigns", icon: Megaphone, keywords: "outbound calls list excel csv bulk do not call", permission: "campaigns:read" },
    ],
  },
  {
    title: "Settings",
    items: [
      { href: "/app/integrations", label: "Integrations", icon: Plug, keywords: "notifications email webhook whatsapp sms calendar crm" },
      { href: "/app/team", label: "Team", icon: Users, keywords: "members invite roles", permission: "members:read" },
      { href: "/app/access-log", label: "Access log", icon: Eye, keywords: "audit hipaa privacy who viewed", permission: "access_log:read" },
      { href: "/app/billing", label: "Billing & usage", icon: CreditCard, keywords: "plan invoices minutes", permission: "billing:read" },
      { href: "/app/settings", label: "Account", icon: Settings, keywords: "profile security password" },
    ],
  },
];

export function isActive(pathname: string, href: string) {
  return href === "/admin" || href === "/app" ? pathname === href : pathname === href || pathname.startsWith(`${href}/`);
}
