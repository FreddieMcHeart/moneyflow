import { describe, expect, it } from 'vitest';
import { categories as t } from './categories';

describe('English texts of Categories (MF-58/T4)', () => {
  it('has its own words for a category and for a subcategory', () => {
    expect([t.categoryName, t.subcategoryName]).toEqual(['Category name', 'Subcategory name']);
    expect([t.renameCategory, t.renameSubcategory]).toEqual(['Rename category', 'Rename subcategory']);
    expect([t.removeCategory, t.removeSubcategory]).toEqual(['Remove category', 'Remove subcategory']);
  });
});
