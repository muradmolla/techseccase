import {
  CheckCircleIcon,
  ExclamationTriangleIcon,
  XCircleIcon,
  InformationCircleIcon,
} from '@heroicons/react/24/outline';

const CONFIG = {
  success: { icon: CheckCircleIcon,        cls: 'bg-emerald-50 border-emerald-200 text-emerald-800' },
  warning: { icon: ExclamationTriangleIcon, cls: 'bg-amber-50   border-amber-200   text-amber-800'   },
  error:   { icon: XCircleIcon,             cls: 'bg-red-50     border-red-200     text-red-800'     },
  info:    { icon: InformationCircleIcon,   cls: 'bg-sky-50     border-sky-200     text-sky-800'     },
};

export default function Alert({ type = 'info', title, children, className = '' }) {
  const { icon: Icon, cls } = CONFIG[type] ?? CONFIG.info;
  return (
    <div className={`flex gap-3 p-4 rounded-xl border ${cls} ${className}`}>
      <Icon className="w-5 h-5 shrink-0 mt-0.5" />
      <div className="text-sm">
        {title && <p className="font-semibold mb-0.5">{title}</p>}
        {children && <div>{children}</div>}
      </div>
    </div>
  );
}
