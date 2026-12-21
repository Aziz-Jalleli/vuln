import { Link } from 'react-router-dom';
import { SearchX } from 'lucide-react';
import { EmptyState } from '../components/ui';

export default function NotFound() {
  return <EmptyState icon={SearchX} title="Page not found" action={<Link className="btn" to="/">Go to the start page</Link>}>The address does not match any page.</EmptyState>;
}
