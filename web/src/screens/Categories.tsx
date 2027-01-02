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
import { useCategoryColour } from '../categoryColour';
import { CrossIcon, LockIcon, PencilIcon, PlusIcon, TrashIcon } from '../components/Icons';
import { QueryState } from '../QueryState';
import { PRESETS } from '../palette';
import { makeStale } from '../makeStale';
import { useTexts } from '../i18n';

const NO_COLOUR = '#000000';
// eslint-disable-next-line no-restricted-syntax -- category names from the server's data, compared and never shown
const PROTECTED = ['Debts', 'Credit', 'Investments', 'Income'];
// Subcategories under Debts are people: the server refuses add, rename and remove there.
// eslint-disable-next-line no-restricted-syntax -- a category name from the server's data, compared and never shown
const PEOPLE = 'Debts';

const errorText = (e: unknown): string => (e instanceof ApiError ? e.detail : e instanceof Error ? e.message : String(e));

interface Edit {
  onError: (message: string | null) => void;
}

// One write: clears the old error, makes every query stale on success, reports the detail on failure.
function useEdit<A>(edit: Edit, run: (arg: A) => Promise<unknown>, onDone?: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (arg: A) => run(arg),
    onMutate: () => edit.onError(null),
    onSuccess: async () => {
      await makeStale(queryClient);
      onDone?.();
    },
    onError: (e) => edit.onError(errorText(e)),
  });
}

const IDLE: Edit = { onError: () => undefined };

function AddForm({ label, variant, edit, add, onClose }: { label: string; variant: 'category' | 'sub'; edit: Edit; add: (name: string) => Promise<unknown>; onClose: () => void }) {
  const t = useTexts();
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
      <input type="text" className={isCat ? 'field' : 'field add-sub-input'} aria-label={label} placeholder={isCat ? t.categories.categoryName : t.categories.subcategoryName} value={name} onChange={(e) => setName(e.target.value)} />
      <button type="submit" className="btn btn-primary" disabled={mutation.isPending}>
        {t.categories.create}
      </button>
      {isCat ? (
        <button type="button" className="btn btn-ghost" onClick={cancel}>
          {t.common.cancel}
        </button>
      ) : (
        <button type="button" className="btn btn-ghost btn-icon" aria-label={t.common.cancel} onClick={cancel}>
          <CrossIcon size={14} />
        </button>
      )}
    </form>
  );
}

function AddSub({ category, edit }: { category: string; edit: Edit }) {
  const t = useTexts();
  const [open, setOpen] = useState(false);
  return (
    <div className="add-sub-wrap">
      {open ? (
        <AddForm label={t.categories.newSubcategoryOf(category)} variant="sub" edit={edit} add={(n) => addSubcategory(category, n)} onClose={() => setOpen(false)} />
      ) : (
        <button type="button" className="add-sub-trigger" aria-label={t.categories.addSubcategoryTo(category)} onClick={() => setOpen(true)}>
          <PlusIcon size={13} />
          {t.categories.addSubcategory}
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
  rename: (newName: string) => Promise<unknown>;
  remove: () => Promise<unknown>;
}

type Mode = 'view' | 'rename' | 'confirm';

// The name, its inline rename and its two-step remove. The three modes share one row, so the row owns the layout.
function EditableName(props: NameProps) {
  const t = useTexts();
  const { name, edit, canChange, variant } = props;
  const [mode, setMode] = useState<Mode>('view');
  const [draft, setDraft] = useState(name);
  const live = edit ?? IDLE;
  const toView = () => {
    edit?.onError(null);
    setMode('view');
  };
  const renameM = useEdit(live, props.rename, toView);
  const removeM = useEdit<void>(live, () => props.remove());
  const save = () => {
    const trimmed = draft.trim();
    if (trimmed !== '') renameM.mutate(trimmed);
  };
  const isCat = variant === 'category';
  const size = isCat ? 15 : 14;
  const cancelBtn = (
    <button type="button" className="btn btn-ghost btn-icon" aria-label={t.common.cancel} onClick={toView}>
      <CrossIcon size={14} />
    </button>
  );
  const nameNode =
    edit !== null && mode === 'rename' ? (
      <input type="text" className={isCat ? 'field cat-rename-input' : 'field sub-rename-input'} aria-label={t.categories.newNameOf(name)} value={draft} onChange={(e) => setDraft(e.target.value)} />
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
        <button type="button" className="btn btn-primary" disabled={renameM.isPending} onClick={save}>
          {t.common.save}
        </button>
        {cancelBtn}
      </>
    );
  } else if (edit !== null && mode === 'confirm') {
    actions = (
      <>
        <button type="button" className="btn btn-primary" disabled={removeM.isPending} onClick={() => removeM.mutate()}>
          {t.categories.confirmRemove}
        </button>
        {cancelBtn}
      </>
    );
  } else if (edit !== null && canChange) {
    actions = (
      <>
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          title={isCat ? t.categories.renameCategory : t.categories.renameSubcategory}
          aria-label={t.categories.rename(name)}
          onClick={() => {
            setDraft(name);
            setMode('rename');
          }}
        >
          <PencilIcon size={size} />
        </button>
        <button type="button" className="btn btn-ghost btn-icon danger" title={isCat ? t.categories.removeCategory : t.categories.removeSubcategory} aria-label={t.categories.remove(name)} onClick={() => setMode('confirm')}>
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

function SubRow({ category, sub, colour, edit }: { category: string; sub: string | null; colour: CSSProperties; edit: Edit | null }) {
  const t = useTexts();
  const canChange = category !== PEOPLE;
  return (
    <li className="cat-entry-sub sub-row">
      <span className="cat-dot" aria-hidden="true" style={colour} />
      {sub === null || edit === null ? (
        (sub ?? t.categories.noSubcategory)
      ) : (
        <EditableName
          variant="sub"
          name={sub}
          canChange={canChange}
          edit={edit}
          rename={(n) => renameSubcategory(category, sub, n)}
          remove={() => removeSubcategory(category, sub)}
        />
      )}
    </li>
  );
}

// One colour write per category. The popover and the notes under the header both read it.
function useColour(category: string) {
  const queryClient = useQueryClient();
  const [saved, setSaved] = useState(false);
  const mutation = useMutation({
    mutationFn: (colour: string) => putCategoryColour(category, colour),
    onSuccess: () => {
      setSaved(true);
      return makeStale(queryClient, { queryKey: ['meta'] });
    },
  });
  return { mutation, saved, setSaved };
}
type Colour = ReturnType<typeof useColour>;

function ColourPopover({ category, stored, colour, onPick }: { category: string; stored: string; colour: Colour; onPick: (hex: string) => void }) {
  const t = useTexts();
  const [draft, setDraft] = useState(stored);
  const [shown, setShown] = useState(stored);
  if (stored !== shown) {
    // meta can land after the row mounts, or a refetch can move the stored colour: follow it
    setShown(stored);
    setDraft(stored);
  }
  const nameId = 'cat-name-' + encodeURIComponent(category);
  return (
    <div className="color-popover" role="group" aria-label={t.categories.coloursFor(category)}>
      {PRESETS.map((hex) => (
        <button
          key={hex}
          type="button"
          className={hex === stored ? 'swatch-btn selected' : 'swatch-btn'}
          style={{ background: hex }}
          aria-label={t.categories.setColour(hex)}
          aria-pressed={hex === stored}
          onClick={() => onPick(hex)}
        />
      ))}
      <div className="cat-edit">
        <input
          type="color"
          aria-label={t.categories.colourOf(category)}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            colour.setSaved(false);
            colour.mutation.reset();
          }}
        />
        <button type="button" className="btn btn-primary" aria-describedby={nameId} disabled={draft === stored || colour.mutation.isPending} onClick={() => colour.mutation.mutate(draft)}>
          {t.common.save}
        </button>
      </div>
    </div>
  );
}

function ColourDot({ category, stored, colour }: { category: string; stored: string; colour: Colour }) {
  const t = useTexts();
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
      <button ref={dot} type="button" className="color-dot" title={t.categories.changeColour} aria-label={t.categories.changeColourFor(category)} aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)} />
      {open ? <ColourPopover category={category} stored={stored} colour={colour} onPick={pick} /> : null}
    </div>
  );
}

interface RowProps {
  entry: CatEntry;
  colourOf: (category: string) => CSSProperties;
  stored: string;
  editable: boolean;
}

function CategoryRow({ entry, colourOf, stored, editable }: RowProps) {
  const t = useTexts();
  const c = entry;
  const [editError, setEditError] = useState<string | null>(null);
  const edit: Edit | null = editable ? { onError: setEditError } : null;
  const colour = useColour(c.category);
  const nameId = 'cat-name-' + encodeURIComponent(c.category);
  return (
    <li className="cat-entry cat-stripe category-card" style={colourOf(c.category)}>
      <EditableName
        variant="category"
        name={c.category}
        nameId={nameId}
        canChange={!PROTECTED.includes(c.category)}
        edit={edit}
        lead={editable ? <ColourDot category={c.category} stored={stored} colour={colour} /> : <span className="color-dot" aria-hidden="true" />}
        badge={
          c.category === PEOPLE ? (
            <span className="chip chip-lock" title={t.categories.debtsLocked}>
              <LockIcon size={11} />
              {t.categories.people}
            </span>
          ) : null
        }
        rename={(n) => renameCategory(c.category, n)}
        remove={() => removeCategory(c.category)}
      />
      {colour.saved ? (
        <div className="cat-edit-note" role="status">
          {t.categories.saved}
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
        <p className="sub-empty">{t.categories.noSubcategories}</p>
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

function TopAdd({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const edit: Edit = { onError: setError };
  const t = useTexts();
  return (
    <>
      {open ? <AddForm label={t.categories.newCategory} variant="category" edit={edit} add={addCategory} onClose={onClose} /> : null}
      {error ? (
        <div className="cat-edit-note cat-edit-error" role="alert">
          {error}
        </div>
      ) : null}
    </>
  );
}

export function CategoriesScreen() {
  const t = useTexts();
  const query = useQuery({ queryKey: ['categories'], queryFn: getCategories });
  const meta = useQuery({ queryKey: ['meta'], queryFn: getMeta, enabled: false });
  const colourOf = useCategoryColour();
  const [adding, setAdding] = useState(false);
  const editable = meta.data !== undefined;
  return (
    <div className="cat-page">
      <header className="page-header">
        <div>
          <p className="eyebrow">{t.categories.eyebrow}</p>
          <h1 className="page-title">{t.nav.categories}</h1>
        </div>
        {editable && !adding ? (
          <div className="header-actions">
            <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
              <PlusIcon size={16} />
              {t.categories.addCategory}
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
        isEmpty={(d) => d.categories.length === 0 && !adding}
      >
        {(d) => (
          <section className="cat-section" role="region" aria-label={t.nav.categories}>
            {editable ? <TopAdd open={adding} onClose={() => setAdding(false)} /> : null}
            <ul className="cat-list categories-grid">
              {d.categories.map((c) => (
                <CategoryRow
                  key={c.category}
                  entry={c}
                  colourOf={colourOf}
                  stored={meta.data?.category_colours?.[c.category] ?? NO_COLOUR}
                  editable={editable}
                />
              ))}
            </ul>
          </section>
        )}
      </QueryState>
    </div>
  );
}
