import { Component } from 'react';
import { ErrorState } from '../ui';

export default class ErrorBoundary extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) { return { error }; }
  render() {
    if (this.state.error) {
      return <ErrorState message={this.state.error.message || 'Unexpected error'} onRetry={() => this.setState({ error: null })} />;
    }
    return this.props.children;
  }
}
