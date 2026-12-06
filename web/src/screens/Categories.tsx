import { useQuery } from '@tanstack/react-query';
import type { CSSProperties } from 'react';
import { getCategories } from '../api';
import { useCategoryColour } from '../categoryColour';
import { QueryState } from '../QueryState';

export function CategoriesScreen() {
  const query = useQuery({ queryKey: ['categories'], queryFn: getCategories });
  const colourOf = useCategoryColour();
  return (
    <>
      <header className="headline page-head">
        <div>
          <h1>Categories</h1>
        </div>
      </header>
      <QueryState
        isPending={query.isPending}
        isError={query.isError}
        error={query.error}
        data={query.data}
        refetch={() => query.refetch()}
        isEmpty={(d) => d.categories.length === 0}
      >
        {(d) => (
          <div className="cycle">
            <section className="panel panel-cream" role="region" aria-labelledby="categories-list">
              <div className="panel-head">
                <h2 id="categories-list">Categories</h2>
              </div>
              <ul className="cat-list">
                {d.categories.map((c) => (
                  <li key={c.category} className="cat-entry cat-stripe" style={{ '--cat': colourOf(c.category) } as CSSProperties}>
                    <div className="cat-entry-name">{c.category}</div>
                    {c.subcategories.length > 0 ? (
                      <ul>
                        {c.subcategories.map((s, i) => (
                          <li key={s ?? 'none-' + i} className="cat-entry-sub">
                            <span className="cat-dot" aria-hidden="true" style={{ '--cat': colourOf(c.category) } as CSSProperties} />
                            {s ?? 'No subcategory'}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </li>
                ))}
              </ul>
            </section>
          </div>
        )}
      </QueryState>
    </>
  );
}
