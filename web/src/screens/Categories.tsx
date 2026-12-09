import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { CSSProperties } from 'react';
import {
  addCategory,
  addSubcategory,
  ApiError,
  getCategories,
  getMeta,
  putCategoryColour,
  removeCategory,
  removeSubcategory,
  renameCategory,
  renameSubcategory,
} from '../api';
import type { CatEntry } from '../api';
import { clearWriteToken, getWriteToken, setWriteToken } from '../writeToken';
import { useCategoryColour } from '../categoryColour';
import { QueryState } from '../QueryState';

const NO_COLOUR = '#000000';
const PROTECTED = ['Debts', 'Credit', 'Investments'];
// Subcategories under Debts are people: the server refuses add, rename and remove there.
const PEOPLE = 'Debts';

const errorText = (e: unknown): string => (e instanceof ApiError ? e.detail : e instanceof Error ? e.message : String(e));

interface Edit {
  token: string | null;
  onUnauthorized: () => void;
  onError: (message: string | null) => void;
}

// One write: clears the old error, refreshes categories and meta on success, reports the detail on failure.
function useEdit<A>(edit: Edit, run: (arg: A, token: string) => Promise<unknown>, onDone?: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (arg: A) => run(arg, edit.token ?? ''),
    onMutate: () => edit.onError(null),
    onSuccess: async () => {
      await Promise.all([queryClient.invalidateQueries({ queryKey: ['categories'] }), queryClient.invalidateQueries({ queryKey: ['meta'] })]);
      onDone?.();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 401) edit.onUnauthorized();
      edit.onError(errorText(e));
    },
  });
}

function AddForm({ label, button, edit, add }: { label: string; button: string; edit: Edit; add: (name: string, token: string) => Promise<unknown> }) {
  const [name, setName] = useState('');
  const mutation = useEdit(edit, add, () => setName(''));
  const submit = () => {
    const trimmed = name.trim();
    if (trimmed !== '') mutation.mutate(trimmed);
  };
  return (
    <div className="cat-add">
      <input type="text" aria-label={label} value={name} onChange={(e) => setName(e.target.value)} />
      <button type="button" disabled={!edit.token || mutation.isPending} onClick={submit}>
        {button}
      </button>
    </div>
  );
}

interface NameProps {
  name: string;
  nameId?: string;
  nameClass?: string;
  canChange: boolean;
  edit: Edit | null;
  rename: (newName: string, token: string) => Promise<unknown>;
  remove: (token: string) => Promise<unknown>;
}

type Mode = 'view' | 'rename' | 'confirm';

function RenameInput({ name, edit, rename, done }: { name: string; edit: Edit; rename: NameProps['rename']; done: () => void }) {
  const [draft, setDraft] = useState(name);
  const mutation = useEdit(edit, rename, done);
  const save = () => {
    const trimmed = draft.trim();
    if (trimmed !== '') mutation.mutate(trimmed);
  };
  return (
    <>
      <input type="text" aria-label={`New name of ${name}`} value={draft} onChange={(e) => setDraft(e.target.value)} />
      <span className="cat-actions">
        <button type="button" disabled={!edit.token || mutation.isPending} onClick={save}>
          Save
        </button>
        <button type="button" onClick={done}>
          Cancel
        </button>
      </span>
    </>
  );
}

function ConfirmRemove({ edit, remove, done }: { edit: Edit; remove: NameProps['remove']; done: () => void }) {
  const mutation = useEdit(edit, (_: void, token: string) => remove(token));
  return (
    <span className="cat-actions">
      <button type="button" disabled={!edit.token || mutation.isPending} onClick={() => mutation.mutate()}>
        Confirm remove
      </button>
      <button type="button" onClick={done}>
        Cancel
      </button>
    </span>
  );
}

function EditableName(props: NameProps) {
  const { name, edit, canChange } = props;
  const [mode, setMode] = useState<Mode>('view');
  const toView = () => {
    edit?.onError(null);
    setMode('view');
  };
  if (edit === null) {
    return (
      <span className={props.nameClass} id={props.nameId}>
        {name}
      </span>
    );
  }
  if (mode === 'rename') return <RenameInput name={name} edit={edit} rename={props.rename} done={toView} />;
  return (
    <>
      <span className={props.nameClass} id={props.nameId}>
        {name}
      </span>
      {mode === 'confirm' ? <ConfirmRemove edit={edit} remove={props.remove} done={toView} /> : null}
      {mode === 'view' && canChange ? (
        <span className="cat-actions">
          <button type="button" disabled={!edit.token} onClick={() => setMode('rename')}>
            Rename
          </button>
          <button type="button" disabled={!edit.token} onClick={() => setMode('confirm')}>
            Remove
          </button>
        </span>
      ) : null}
    </>
  );
}

function SubRow({ category, sub, colour, edit }: { category: string; sub: string | null; colour: string; edit: Edit | null }) {
  const canChange = category !== PEOPLE;
  return (
    <li className="cat-entry-sub">
      <span className="cat-dot" aria-hidden="true" style={{ '--cat': colour } as CSSProperties} />
      {sub === null || edit === null ? (
        (sub ?? 'No subcategory')
      ) : (
        <EditableName
          name={sub}
          canChange={canChange}
          edit={edit}
          rename={(n, t) => renameSubcategory(category, sub, n, t)}
          remove={(t) => removeSubcategory(category, sub, t)}
        />
      )}
    </li>
  );
}

function ColourEdit({ category, stored, token, onUnauthorized }: { category: string; stored: string; token: string | null; onUnauthorized: () => void }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(stored);
  const [shown, setShown] = useState(stored);
  if (stored !== shown) {
    // meta can land after the row mounts, or a refetch can move the stored colour: follow it
    setShown(stored);
    setDraft(stored);
  }
  const [saved, setSaved] = useState(false);
  const mutation = useMutation({
    mutationFn: (colour: string) => putCategoryColour(category, colour, token ?? ''),
    onSuccess: () => {
      setSaved(true);
      return queryClient.invalidateQueries({ queryKey: ['meta'] });
    },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 401) onUnauthorized();
    },
  });
  const nameId = `cat-name-${encodeURIComponent(category)}`;
  return (
    <>
      <div className="cat-edit">
        <input
          type="color"
          aria-label={`Colour of ${category}`}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            setSaved(false);
            mutation.reset();
          }}
        />
        <button type="button" aria-describedby={nameId} disabled={draft === stored || !token || mutation.isPending} onClick={() => mutation.mutate(draft)}>
          Save
        </button>
      </div>
      {!token ? <div className="cat-edit-note">Enter the write token to save</div> : null}
      {saved ? (
        <div className="cat-edit-note" role="status">
          Saved
        </div>
      ) : null}
      {mutation.error ? (
        <div className="cat-edit-note cat-edit-error" role="alert">
          {errorText(mutation.error)}
        </div>
      ) : null}
    </>
  );
}

interface RowProps {
  entry: CatEntry;
  colourOf: (category: string) => string;
  stored: string;
  token: string | null;
  editable: boolean;
  onUnauthorized: () => void;
}

function CategoryRow({ entry, colourOf, stored, token, editable, onUnauthorized }: RowProps) {
  const c = entry;
  const [editError, setEditError] = useState<string | null>(null);
  const edit: Edit | null = editable ? { token, onUnauthorized, onError: setEditError } : null;
  const nameId = `cat-name-${encodeURIComponent(c.category)}`;
  return (
    <li className="cat-entry cat-stripe" style={{ '--cat': colourOf(c.category) } as CSSProperties}>
      <div className="cat-entry-head">
        <EditableName
          name={c.category}
          nameId={nameId}
          nameClass="cat-entry-name"
          canChange={!PROTECTED.includes(c.category)}
          edit={edit}
          rename={(n, t) => renameCategory(c.category, n, t)}
          remove={(t) => removeCategory(c.category, t)}
        />
        {editable ? <ColourEdit category={c.category} stored={stored} token={token} onUnauthorized={onUnauthorized} /> : null}
      </div>
      {editError ? (
        <div className="cat-edit-note cat-edit-error" role="alert">
          {editError}
        </div>
      ) : null}
      <ul>
        {c.subcategories.map((s, i) => (
          <SubRow key={s ?? 'none-' + i} category={c.category} sub={s} colour={colourOf(c.category)} edit={edit} />
        ))}
      </ul>
      {edit && c.category !== PEOPLE ? <AddForm label={`New subcategory of ${c.category}`} button="Add" edit={edit} add={(n, t) => addSubcategory(c.category, n, t)} /> : null}
    </li>
  );
}

function TokenField({ token, setToken }: { token: string | null; setToken: (t: string | null) => void }) {
  const [typed, setTyped] = useState('');
  if (token) {
    return (
      <div className="cat-token">
        <span className="cat-token-kept">
          <span className="cat-token-dot" aria-hidden="true" />
          <span>Write token kept in this browser</span>
        </span>
        <button
          type="button"
          className="btn-link-muted"
          onClick={() => {
            clearWriteToken();
            setToken(null);
          }}
        >
          Clear token
        </button>
      </div>
    );
  }
  const keep = () => {
    const t = typed.trim();
    if (t === '') return;
    setWriteToken(t);
    setToken(t);
    setTyped('');
  };
  return (
    <div className="cat-token">
      <div className="cat-token-field">
        <div className="cat-token-row">
          <input
            type="password"
            aria-label="Write token"
            placeholder="Write token"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
          <button type="button" onClick={keep}>
            Keep token
          </button>
        </div>
        <span className="cat-token-hint">Enter the write token to save</span>
      </div>
    </div>
  );
}

function TopAdd({ token, onUnauthorized }: { token: string | null; onUnauthorized: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const edit: Edit = { token, onUnauthorized, onError: setError };
  return (
    <>
      <AddForm label="New category" button="Add category" edit={edit} add={addCategory} />
      {error ? (
        <div className="cat-edit-note cat-edit-error" role="alert">
          {error}
        </div>
      ) : null}
    </>
  );
}

export function CategoriesScreen() {
  const query = useQuery({ queryKey: ['categories'], queryFn: getCategories });
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta, enabled: false });
  const colourOf = useCategoryColour();
  const [token, setToken] = useState<string | null>(() => getWriteToken());
  const onUnauthorized = () => {
    clearWriteToken();
    setToken(null);
  };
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
              {meta.data !== undefined ? <TokenField token={token} setToken={setToken} /> : null}
              {meta.data !== undefined ? <TopAdd token={token} onUnauthorized={onUnauthorized} /> : null}
              <ul className="cat-list">
                {d.categories.map((c) => (
                  <CategoryRow
                    key={c.category}
                    entry={c}
                    colourOf={colourOf}
                    stored={meta.data?.category_colours?.[c.category] ?? NO_COLOUR}
                    token={token}
                    editable={meta.data !== undefined}
                    onUnauthorized={onUnauthorized}
                  />
                ))}
              </ul>
            </section>
          </div>
        )}
      </QueryState>
    </>
  );
}
