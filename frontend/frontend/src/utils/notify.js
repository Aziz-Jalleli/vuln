import { toast } from 'sonner';

// The message doubles as the toast id, so the same notification is never stacked twice.
export const notify = {
  success: (m, o) => toast.success(m, { id: m, ...o }),
  error: (m, o) => toast.error(m, { id: m, ...o }),
  warning: (m, o) => toast.warning(m, { id: m, ...o }),
  info: (m, o) => toast.info(m, { id: m, ...o }),
  loading: (m, o) => toast.loading(m, o),
  promise: (p, messages) => toast.promise(p, messages),
  dismiss: (id) => toast.dismiss(id),
};
