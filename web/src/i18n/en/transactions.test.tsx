import { describe, expect, it } from 'vitest';
import { transactions as t } from './transactions';

describe('English texts of Transactions and its editor (MF-58/T4)', () => {
  it.each([
    [0, '2099-02 · 0 transactions'],
    [1, '2099-02 · 1 transaction'],
    [2, '2099-02 · 2 transactions'],
    [5, '2099-02 · 5 transactions'],
  ])('the line under the title for %i', (count, words) => {
    expect(t.headline('2099-02', count)).toBe(words);
  });

  it('names the pencil and the toast by what they do', () => {
    expect([t.editCategory, t.editMonth]).toEqual(['Edit category', 'Edit month']);
    expect([t.categorySaved, t.notCounted]).toEqual(['Category saved', 'Not counted']);
  });

  it('names a group table with and without a subcategory or a category', () => {
    expect(t.groupTable('Food', null)).toBe('Food table');
    expect(t.groupTable('Food', 'Cafe')).toBe('Food, Cafe table');
    expect(t.groupTable(null, null)).toBe('Uncategorised table');
    expect(t.groupTable(null, 'Cafe')).toBe('Uncategorised, Cafe table');
  });

  it('says from which day a salary month counts', () => {
    expect(t.countsFrom('5 Jan', false)).toBe('Counts from 5 Jan');
    expect(t.countsFrom('5 Jan', true)).toBe('Counts from 5 Jan, the day it came');
  });
});
