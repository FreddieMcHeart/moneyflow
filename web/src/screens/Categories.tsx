import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import type { CSSProperties, FormEvent, ReactNode } from 'react';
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
// The Juice swatches, in the Juice order (design/juice-categories-light.html).
const SWATCHES = ['#c97b43', '#306f4e', '#d94336', '#b98d55', '#5b7cfa', '#9b6dd7', '#3b9a9c', '#8c8580'];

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

// Inline icons copied from the Juice page.
function Icon({ size, width = 1.75, children }: { size: number; width?: number; children: ReactNode }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}
const PencilIcon = ({ size }: { size: number }) => (
  <Icon size={size}>
    <path d="M12 20h9" />
    <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z" />
  </Icon>
);
const TrashIcon = ({ size }: { size: number }) => (
  <Icon size={size}>
    <polyline points="3 6 5 6 21 6" />
    <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
  </Icon>
);
const PlusIcon = ({ size }: { size: number }) => (
  <Icon size={size} width={2}>
    <line x1="12" y1="5" x2="12" y2="19" />
    <line x1="5" y1="12" x2="19" y2="12" />
  </Icon>
);
const CrossIcon = ({ size }: { size: number }) => (
  <Icon size={size} width={2}>
    <line x1="18" y1="6" x2="6" y2="18" />
    <line x1="6" y1="6" x2="18" y2="18" />
  </Icon>
);
const LockIcon = ({ size }: { size: number }) => (
  <Icon size={size} width={2}>
    <rect x="3" y="11" width="18" height="11" rx="2" />
    <path d="M7 11V7a5 5 0 0 1 10 0v4" />
  </Icon>
);

const IDLE: Edit = { token: null, onUnauthorized: () => undefined, onError: () => undefined };

function AddForm({ label, variant, edit, add, onClose }: { label: string; variant: 'category' | 'sub'; edit: Edit; add: (name: string, token: string) => Promise<unknown>; onClose: () => void }) {
  const [name, setName] = useState('');
  const mutation = useEdit(edit, add, () => {
    setName('');
    onClose();
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (trimmed !== '') mutation.mutate(trimmed);
  };
  const cancel = () => {
    edit.onError(null);
    onClose();
  };
  const isCat = variant === 'category';
  return (
    <form className={isCat ? 'add-category-panel' : 'add-sub-form'} onSubmit={submit}>
      <input type="text" className={isCat ? undefined : 'add-sub-input'} aria-label={label} placeholder={isCat ? 'Category name' : 'Subcategory name'} value={name} onChange={(e) => setName(e.target.value)} />
      <button type="submit" className={isCat ? 'btn-primary' : 'btn-token btn-token-sm'} disabled={!edit.token || mutation.isPending}>
        Create
      </button>
      {isCat ? (
        <button type="button" className="btn-ghost" onClick={cancel}>
          Cancel
        </button>
      ) : (
        <button type="button" className="icon-btn" aria-label="Cancel" onClick={cancel}>
          <CrossIcon size={14} />
        </button>
      )}
    </form>
  );
}

function AddSub({ category, edit }: { category: string; edit: Edit }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="add-sub-wrap">
      {open ? (
        <AddForm label={'New subcategory of ' + category} variant="sub" edit={edit} add={(n, t) => addSubcategory(category, n, t)} onClose={() => setOpen(false)} />
      ) : (
        <button type="button" className="add-sub-trigger" aria-label={'Add subcategory to ' + category} disabled={!edit.token} onClick={() => setOpen(true)}>
          <PlusIcon size={13} />
          Add subcategory
        </button>
      )}
    </div>
  );
}

interface NameProps {
  variant: 'category' | 'sub';
  name: string;
  nameId?: string;
  canChange: boolean;
  edit: Edit | null;
  lead?: ReactNode;
  badge?: ReactNode;
  rename: (newName: string, token: string) => Promise<unknown>;
  remove: (token: string) => Promise<unknown>;
}

type Mode = 'view' | 'rename' | 'confirm';

// The name, its inline rename and its two-step remove. The three modes share one row, so the row owns the layout.
function EditableName(props: NameProps) {
  const { name, edit, canChange, variant } = props;
  const [mode, setMode] = useState<Mode>('view');
  const [draft, setDraft] = useState(name);
  const live = edit ?? IDLE;
  const toView = () => {
    edit?.onError(null);
    setMode('view');
  };
  const renameM = useEdit(live, props.rename, toView);
  const removeM = useEdit(live, (_: void, token: string) => props.remove(token));
  const save = () => {
    const trimmed = draft.trim();
    if (trimmed !== '') renameM.mutate(trimmed);
  };
  const isCat = variant === 'category';
  const size = isCat ? 15 : 14;
  const cancelBtn = (
    <button type="button" className="icon-btn" aria-label="Cancel" onClick={toView}>
      <CrossIcon size={14} />
    </button>
  );
  const nameNode =
    edit !== null && mode === 'rename' ? (
      <input type="text" className={isCat ? 'cat-rename-input' : 'sub-rename-input'} aria-label={'New name of ' + name} value={draft} onChange={(e) => setDraft(e.target.value)} />
    ) : isCat ? (
      <h2 className="cat-entry-name" id={props.nameId}>
        {name}
      </h2>
    ) : (
      <span className="sub-name">{name}</span>
    );
  let actions: ReactNode = null;
  if (edit !== null && mode === 'rename') {
    actions = (
      <>
        <button type="button" className="btn-token btn-token-sm" disabled={!edit.token || renameM.isPending} onClick={save}>
          Save
        </button>
        {cancelBtn}
      </>
    );
  } else if (edit !== null && mode === 'confirm') {
    actions = (
      <>
        <button type="button" className="btn-token btn-token-sm" disabled={!edit.token || removeM.isPending} onClick={() => removeM.mutate()}>
          Confirm remove
        </button>
        {cancelBtn}
      </>
    );
  } else if (edit !== null && canChange) {
    actions = (
      <>
        <button
          type="button"
          className="icon-btn"
          title={isCat ? 'Rename category' : 'Rename subcategory'}
          aria-label={'Rename ' + name}
          disabled={!edit.token}
          onClick={() => {
            setDraft(name);
            setMode('rename');
          }}
        >
          <PencilIcon size={size} />
        </button>
        <button type="button" className="icon-btn danger" title={isCat ? 'Remove category' : 'Remove subcategory'} aria-label={'Remove ' + name} disabled={!edit.token} onClick={() => setMode('confirm')}>
          <TrashIcon size={size} />
        </button>
      </>
    );
  }
  if (isCat) {
    return (
      <div className="cat-header">
        <div className="cat-identity">
          {props.lead}
          {nameNode}
        </div>
        <div className="cat-meta">
          {props.badge}
          {actions}
        </div>
      </div>
    );
  }
  return (
    <div className="sub-row-main">
      {nameNode}
      {actions ? <div className="sub-actions">{actions}</div> : null}
    </div>
  );
}

function SubRow({ category, sub, colour, edit }: { category: string; sub: string | null; colour: string; edit: Edit | null }) {
  const canChange = category !== PEOPLE;
  return (
    <li className="cat-entry-sub sub-row">
      <span className="cat-dot" aria-hidden="true" style={{ '--cat': colour } as CSSProperties} />
      {sub === null || edit === null ? (
        (sub ?? 'No subcategory')
      ) : (
        <EditableName
          variant="sub"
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

// One colour write per category. The popover and the notes under the header both read it.
function useColour(category: string, token: string | null, onUnauthorized: () => void) {
  const queryClient = useQueryClient();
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
  return { mutation, saved, setSaved };
}
type Colour = ReturnType<typeof useColour>;

function ColourPopover({ category, stored, token, colour, onPick }: { category: string; stored: string; token: string | null; colour: Colour; onPick: (hex: string) => void }) {
  const [draft, setDraft] = useState(stored);
  const [shown, setShown] = useState(stored);
  if (stored !== shown) {
    // meta can land after the row mounts, or a refetch can move the stored colour: follow it
    setShown(stored);
    setDraft(stored);
  }
  const nameId = 'cat-name-' + encodeURIComponent(category);
  return (
    <div className="color-popover" role="group" aria-label={'Colours for ' + category}>
      {SWATCHES.map((hex) => (
        <button
          key={hex}
          type="button"
          className={hex === stored ? 'swatch-btn selected' : 'swatch-btn'}
          style={{ background: hex }}
          aria-label={'Set colour ' + hex}
          aria-pressed={hex === stored}
          disabled={!token}
          onClick={() => onPick(hex)}
        />
      ))}
      <div className="cat-edit">
        <input
          type="color"
          aria-label={'Colour of ' + category}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            colour.setSaved(false);
            colour.mutation.reset();
          }}
        />
        <button type="button" className="btn-token btn-token-sm" aria-describedby={nameId} disabled={draft === stored || !token || colour.mutation.isPending} onClick={() => colour.mutation.mutate(draft)}>
          Save
        </button>
      </div>
    </div>
  );
}

function ColourDot({ category, stored, token, colour }: { category: string; stored: string; token: string | null; colour: Colour }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const dot = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      setOpen(false);
      dot.current?.focus();
    };
    const onDown = (e: MouseEvent) => {
      if (wrap.current && e.target instanceof Node && !wrap.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onDown);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onDown);
    };
  }, [open]);
  const pick = (hex: string) => {
    colour.setSaved(false);
    colour.mutation.mutate(hex);
    setOpen(false);
    dot.current?.focus();
  };
  return (
    <div className="color-dot-wrap" ref={wrap}>
      <button ref={dot} type="button" className="color-dot" title="Change colour" aria-label={'Change colour for ' + category} aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)} />
      {open ? <ColourPopover category={category} stored={stored} token={token} colour={colour} onPick={pick} /> : null}
    </div>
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
  const colour = useColour(c.category, token, onUnauthorized);
  const nameId = 'cat-name-' + encodeURIComponent(c.category);
  return (
    <li className="cat-entry cat-stripe category-card" style={{ '--cat': colourOf(c.category) } as CSSProperties}>
      <EditableName
        variant="category"
        name={c.category}
        nameId={nameId}
        canChange={!PROTECTED.includes(c.category)}
        edit={edit}
        lead={editable ? <ColourDot category={c.category} stored={stored} token={token} colour={colour} /> : <span className="color-dot" aria-hidden="true" />}
        badge={
          c.category === PEOPLE ? (
            <span className="lock-pill" title="Debts cannot be renamed or removed">
              <LockIcon size={11} />
              People
            </span>
          ) : null
        }
        rename={(n, t) => renameCategory(c.category, n, t)}
        remove={(t) => removeCategory(c.category, t)}
      />
      {colour.saved ? (
        <div className="cat-edit-note" role="status">
          Saved
        </div>
      ) : null}
      {colour.mutation.error ? (
        <div className="cat-edit-note cat-edit-error" role="alert">
          {errorText(colour.mutation.error)}
        </div>
      ) : null}
      {editError ? (
        <div className="cat-edit-note cat-edit-error" role="alert">
          {editError}
        </div>
      ) : null}
      {c.subcategories.length === 0 ? (
        <p className="sub-empty">No subcategories</p>
      ) : (
        <ul className="sub-list">
          {c.subcategories.map((s, i) => (
            <SubRow key={s ?? 'none-' + i} category={c.category} sub={s} colour={colourOf(c.category)} edit={edit} />
          ))}
        </ul>
      )}
      {edit && c.category !== PEOPLE ? <AddSub category={c.category} edit={edit} /> : null}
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

function TopAdd({ token, onUnauthorized, open, onClose }: { token: string | null; onUnauthorized: () => void; open: boolean; onClose: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const edit: Edit = { token, onUnauthorized, onError: setError };
  return (
    <>
      {open ? <AddForm label="New category" variant="category" edit={edit} add={addCategory} onClose={onClose} /> : null}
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
  const [adding, setAdding] = useState(false);
  const onUnauthorized = () => {
    clearWriteToken();
    setToken(null);
  };
  const editable = meta.data !== undefined;
  return (
    <div className="cat-page">
      <header className="page-header">
        <div>
          <p className="eyebrow">Spending structure</p>
          <h1 className="page-title">Categories</h1>
        </div>
        {editable && !adding ? (
          <div className="header-actions">
            <button type="button" className="btn-primary" disabled={!token} onClick={() => setAdding(true)}>
              <PlusIcon size={16} />
              Add category
            </button>
          </div>
        ) : null}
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
          <section className="cat-section" role="region" aria-label="Categories">
            {editable ? <TokenField token={token} setToken={setToken} /> : null}
            {editable ? <TopAdd token={token} onUnauthorized={onUnauthorized} open={adding} onClose={() => setAdding(false)} /> : null}
            <ul className="cat-list categories-grid">
              {d.categories.map((c) => (
                <CategoryRow
                  key={c.category}
                  entry={c}
                  colourOf={colourOf}
                  stored={meta.data?.category_colours?.[c.category] ?? NO_COLOUR}
                  token={token}
                  editable={editable}
                  onUnauthorized={onUnauthorized}
                />
              ))}
            </ul>
          </section>
        )}
      </QueryState>
    </div>
  );
}
