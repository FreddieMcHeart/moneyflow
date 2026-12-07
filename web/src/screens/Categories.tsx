import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { CSSProperties } from 'react';
import { ApiError, getCategories, getMeta, putCategoryColour } from '../api';
import type { CatEntry } from '../api';
import { clearWriteToken, getWriteToken, setWriteToken } from '../writeToken';
import { useCategoryColour } from '../categoryColour';
import { QueryState } from '../QueryState';

const NO_COLOUR = '#000000';

function CategoryRow({
  entry,
  colourOf,
  stored,
  token,
  editable,
  onUnauthorized,
}: {
  entry: CatEntry;
  colourOf: (category: string) => string;
  stored: string;
  token: string | null;
  editable: boolean;
  onUnauthorized: () => void;
}) {
  const queryClient = useQueryClient();
  const c = entry;
  const [draft, setDraft] = useState(stored);
  const [shown, setShown] = useState(stored);
  if (stored !== shown) {
    // meta can land after the row mounts, or a refetch can move the stored colour: follow it
    setShown(stored);
    setDraft(stored);
  }
  const [saved, setSaved] = useState(false);
  const mutation = useMutation({
    mutationFn: (colour: string) => putCategoryColour(c.category, colour, token ?? ''),
    onSuccess: () => {
      setSaved(true);
      return queryClient.invalidateQueries({ queryKey: ['meta'] });
    },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
    },
  });
  const dirty = draft !== stored;
  const nameId = `cat-name-${encodeURIComponent(c.category)}`;
  const error = mutation.error;
  const message = error ? (error instanceof ApiError ? error.detail : error.message) : null;
  return (
    <li className="cat-entry cat-stripe" style={{ '--cat': colourOf(c.category) } as CSSProperties}>
      <div className="cat-entry-head">
        <div className="cat-entry-name" id={nameId}>{c.category}</div>
        {editable ? (
          <div className="cat-edit">
            <input
              type="color"
              aria-label={`Colour of ${c.category}`}
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                setSaved(false);
                mutation.reset();
              }}
            />
            <button type="button" aria-describedby={nameId} disabled={!dirty || !token || mutation.isPending} onClick={() => mutation.mutate(draft)}>
              Save
            </button>
          </div>
        ) : null}
      </div>
      {editable && !token ? <div className="cat-edit-note">Enter the write token to save</div> : null}
      {editable && saved ? <div className="cat-edit-note" role="status">Saved</div> : null}
      {editable && message ? (
        <div className="cat-edit-note cat-edit-error" role="alert">
          {message}
        </div>
      ) : null}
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
  );
}

export function CategoriesScreen() {
  const query = useQuery({ queryKey: ['categories'], queryFn: getCategories });
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta, enabled: false });
  const colourOf = useCategoryColour();
  const [token, setToken] = useState<string | null>(() => getWriteToken());
  const [typed, setTyped] = useState('');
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
              {meta.data !== undefined ? (
                <div className="cat-token">
                  {token ? (
                    <button
                      type="button"
                      onClick={() => {
                        clearWriteToken();
                        setToken(null);
                      }}
                    >
                      Forget token
                    </button>
                  ) : (
                    <>
                      <input type="password" aria-label="Write token" value={typed} onChange={(e) => setTyped(e.target.value)} />
                      <button
                        type="button"
                        onClick={() => {
                          const t = typed.trim();
                          if (t === '') return;
                          setWriteToken(t);
                          setToken(t);
                          setTyped('');
                        }}
                      >
                        Keep token
                      </button>
                    </>
                  )}
                </div>
              ) : null}
              <ul className="cat-list">
                {d.categories.map((c) => {
                  const stored = meta.data?.category_colours?.[c.category] ?? NO_COLOUR;
                  return (
                    <CategoryRow
                      key={c.category}
                      entry={c}
                      colourOf={colourOf}
                      stored={stored}
                      token={token}
                      editable={meta.data !== undefined}
                      onUnauthorized={() => {
                        clearWriteToken();
                        setToken(null);
                      }}
                    />
                  );
                })}
              </ul>
            </section>
          </div>
        )}
      </QueryState>
    </>
  );
}
