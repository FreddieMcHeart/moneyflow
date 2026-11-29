import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Headline } from './Headline';

describe('Headline', () => {
  it('renders the title as an h1', () => {
    render(<Headline title="Coming in MF-10/T3" />);
    expect(screen.getByRole('heading', { level: 1, name: 'Coming in MF-10/T3' })).toBeInTheDocument();
  });

  it('renders the sub line when given', () => {
    render(<Headline title="November cycle" sub="10 Nov – 9 Dec · day 19 of 30" />);
    expect(screen.getByText('10 Nov – 9 Dec · day 19 of 30')).toBeInTheDocument();
  });
});
