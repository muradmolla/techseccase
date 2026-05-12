import { NavLink } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import {
  ArrowUpTrayIcon,
  ArrowPathIcon,
  TableCellsIcon,
  ChartBarIcon,
  ShieldExclamationIcon,
  ArrowRightOnRectangleIcon,
} from '@heroicons/react/24/outline';

const NAV = [
  { to: '/upload',     icon: ArrowUpTrayIcon,        label: 'Upload' },
  { to: '/sync',       icon: ArrowPathIcon,           label: 'Sync' },
  { to: '/data',       icon: TableCellsIcon,          label: 'Data' },
  { to: '/profiling',  icon: ChartBarIcon,            label: 'Profiling' },
  { to: '/validation', icon: ShieldExclamationIcon,   label: 'Validation' },
];

export default function Sidebar() {
  const { tenantId, logout } = useAuth();

  return (
    <aside className="w-60 bg-indigo-950 text-white flex flex-col shrink-0">
      {/* Logo */}
      <div className="px-5 py-6 border-b border-indigo-800">
        <p className="text-lg font-bold tracking-tight">TeamSec</p>
        <p className="text-xs text-indigo-400 mt-0.5">Financial Data Adapter</p>
      </div>

      {/* Tenant badge */}
      <div className="px-4 py-3 border-b border-indigo-800">
        <p className="text-xs text-indigo-400 uppercase tracking-wider mb-1">Active tenant</p>
        <span className="inline-flex items-center gap-1.5 bg-indigo-800 rounded-md px-2.5 py-1 text-sm font-mono font-medium">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 inline-block" />
          {tenantId}
        </span>
      </div>

      {/* Navigation */}
      <nav className="flex-1 px-3 py-4 space-y-0.5">
        {NAV.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                isActive
                  ? 'bg-indigo-700 text-white'
                  : 'text-indigo-300 hover:bg-indigo-800 hover:text-white'
              }`
            }
          >
            <Icon className="w-4.5 h-4.5 w-5 h-5 shrink-0" />
            {label}
          </NavLink>
        ))}
      </nav>

      {/* Logout */}
      <div className="px-3 py-4 border-t border-indigo-800">
        <button
          onClick={logout}
          className="flex items-center gap-3 px-3 py-2.5 w-full rounded-lg text-sm text-indigo-300 hover:bg-indigo-800 hover:text-white transition-colors"
        >
          <ArrowRightOnRectangleIcon className="w-5 h-5 shrink-0" />
          Logout
        </button>
      </div>
    </aside>
  );
}
