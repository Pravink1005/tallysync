import React, { useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  BookOpen,
  Building2,
  CheckCircle2,
  CloudOff,
  Copy,
  History,
  NotebookPen,
  Plus,
  Send,
  ShieldAlert,
  Trash2,
  X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { useCompanies, useTallyOnline } from '../components/Common/useCompanies';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { PageHeader } from '../components/Common/PageHeader';
import { TypeOrPick } from '../components/Common/TypeOrPick';
import { GroupTag, groupFor } from '../components/Common/GroupTag';
import { AttachmentPicker } from '../components/Attachments/AttachmentPicker';
import { AttachmentButton } from '../components/Attachments/AttachmentViewer';
import { uploadFiles } from '../components/Attachments/attachments';
import { ConfirmDeleteModal } from '../components/Customers/ConfirmDeleteModal';
import {
  BLOCKED_ENTRY_GROUPS,
  MASTER_GROUPS,
  masterGroupOf,
  resolveEntryGroupState,
  sameMasterName,
} from '../utils/masterLedgers';
import { apiError } from '../utils/customerChanges';
import { formatDisplayDate, formatINR } from '../utils/formatters';
import { api } from '../services/api';
import type { MastersData } from '../types';

type Side = 'Dr' | 'Cr';
type PresetKey = 'blank' | 'depreciation' | 'accrual' | 'transfer';

interface DraftLine {
  id: string;
  side: Side;
  ledger: string;
  amount: string;
  group: string;
  groupDirty: boolean;
  newParent: string;
}

interface JournalRecordLine {
  side: Side;
  ledger: string;
  amount: number;
}

export interface JournalRecord {
  id: string;
  company: string;
  master_id: string;
  date: string;
  reference: string;
  narration: string;
  total: number;
  dr: JournalRecordLine[];
  cr: JournalRecordLine[];
  attachments: string[];
  created_by: string;
  created_at: string;
  undone: boolean;
  undone_by?: string | null;
  undo_reason?: string | null;
}

interface ResolvedDraftLine {
  line: DraftLine;
  paise: number;
  groupState: ReturnType<typeof resolveEntryGroupState>;
  existingBlockedGroup: string;
  lineError: string;
}

const PL_AFFECTING_GROUPS = new Set([
  'direct expenses',
  'indirect expenses',
  'direct incomes',
  'indirect incomes',
  'purchase accounts',
  'sales accounts',
]);

const todayISO = () => {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

const toPaise = (raw: string): number => {
  const n = Number(raw);
  if (!Number.isFinite(n) || n <= 0) return 0;
  return Math.round(n * 100);
};

const paiseToInput = (p: number) => (p / 100).toFixed(2);

const makeLine = (
  id: string,
  side: Side,
  ledger = '',
  group = '',
  amount = '',
): DraftLine => ({
  id,
  side,
  ledger,
  amount,
  group,
  groupDirty: Boolean(group),
  newParent: '',
});

let rowSeq = 0;
const nextRowId = () => `jline-${++rowSeq}`;

const initialLines = (): DraftLine[] => [
  makeLine(nextRowId(), 'Dr'),
  makeLine(nextRowId(), 'Cr'),
];

const inputClass =
  'w-full bg-background border border-border text-text text-xs rounded-lg py-2 px-3 focus:outline-none focus:border-primary';

export const JournalPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { success } = useToast();
  const { companies, company, setCompany } = useCompanies();
  const tallyOnline = useTallyOnline();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [copiedDraft, setCopiedDraft] = useState<{ seq: number; item: JournalRecord } | null>(null);

  const canJournal = hasPermission('journal');

  const { data: recentData } = useQuery<{ items: JournalRecord[] }>({
    queryKey: ['journals', company],
    queryFn: async () => (await api.get('/journals', { params: { company } })).data,
    enabled: Boolean(company) && canJournal,
    staleTime: 10000,
    retry: false,
  });
  const activeCount = (recentData?.items || []).filter((i) => !i.undone).length;

  if (!canJournal) {
    return (
      <div className="w-full space-y-3">
        <PageHeader
          compact
          icon={NotebookPen}
          title="Journal (F7)"
          subtitle="Non-cash adjustments (depreciation, accruals, ledger transfers)."
        />
        <div
          className="bg-surface border border-border rounded-xl p-6 text-sm text-text flex items-start gap-3"
          role="alert"
        >
          <ShieldAlert className="w-5 h-5 text-error shrink-0 mt-0.5" />
          <div>
            <p className="font-bold">Permission required</p>
            <p className="text-xs text-text-muted mt-1">
              You do not have permission to post Journal (F7) entries. Ask an administrator to grant Journal access.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="w-full space-y-3">
      <PageHeader
        compact
        icon={NotebookPen}
        title="Journal (F7)"
        subtitle="Non-cash adjustments (depreciation, accruals, provisions, ledger transfers). Debit and Credit must match to the paise."
        actions={
          <>
            <label className="flex items-center gap-1.5 text-2xs font-bold uppercase tracking-wider text-text-muted">
              <Building2 className="w-4 h-4 text-primary" /> Company *
              <select
                value={company}
                onChange={(e) => setCompany(e.target.value)}
                aria-label="Company"
                className="bg-background border border-border text-text font-bold text-xs rounded-md px-2.5 py-1.5 normal-case tracking-normal focus:outline-none focus:border-primary cursor-pointer"
              >
                {companies.length === 0 && <option value="">No company open in Tally Prime</option>}
                <CompanyOptions companies={companies} />
              </select>
            </label>
            <button
              type="button"
              data-testid="open-recent-journals"
              onClick={() => setDrawerOpen(true)}
              disabled={!company}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold border border-border rounded-lg text-text bg-surface hover:bg-surface-raised disabled:opacity-50 transition"
            >
              <History className="w-3.5 h-3.5 text-primary" />
              <span>Recent Journals</span>
              {activeCount > 0 && (
                <span className="px-1.5 py-0.2 rounded-full bg-primary/15 text-primary text-3xs font-extrabold">
                  {activeCount}
                </span>
              )}
            </button>
          </>
        }
      />

      {tallyOnline === false && (
        <div
          className="flex items-start gap-3 p-3 rounded-lg border border-warn/40 bg-warn/10 text-xs text-text"
          role="status"
        >
          <CloudOff className="w-5 h-5 text-warn shrink-0 mt-0.5" />
          <div className="space-y-0.5">
            <div className="font-bold text-sm">Tally Prime is offline.</div>
            <div className="text-text-muted">
              Journal (F7) posts directly into Tally Prime and cannot be queued offline. Start Tally Prime to post or undo a journal.
            </div>
          </div>
        </div>
      )}

      {!company ? (
        <div className="bg-surface border border-border rounded-xl p-6 text-xs text-text-muted">
          Open a company in Tally Prime to post a Journal voucher.
        </div>
      ) : (
        <JournalForm
          key={`${company}-${copiedDraft?.seq || 0}`}
          company={company}
          tallyOnline={tallyOnline}
          initialDraft={copiedDraft?.item}
          onOpenRecent={() => setDrawerOpen(true)}
        />
      )}

      {drawerOpen && company && (
        <RecentJournalsDrawer
          company={company}
          tallyOnline={tallyOnline}
          items={recentData?.items || []}
          onCopy={(item) => {
            setCopiedDraft((prev) => ({ seq: (prev?.seq || 0) + 1, item }));
            setDrawerOpen(false);
            success('Copied journal lines to the form. Check the date and post.');
          }}
          onClose={() => setDrawerOpen(false)}
        />
      )}
    </div>
  );
};

interface JournalFormProps {
  company: string;
  tallyOnline: boolean | undefined;
  initialDraft?: JournalRecord;
  onOpenRecent: () => void;
}

const linesFromRecord = (draft?: JournalRecord): DraftLine[] => {
  if (!draft) return initialLines();
  const rows = [...(draft.dr || []), ...(draft.cr || [])].map((l) =>
    makeLine(nextRowId(), l.side, l.ledger, '', String(l.amount ?? '')),
  );
  return rows.length >= 2 ? rows : initialLines();
};

const JournalForm: React.FC<JournalFormProps> = ({ company, tallyOnline, initialDraft, onOpenRecent }) => {
  const { success, error: toastError } = useToast();
  const qc = useQueryClient();

  const [preset, setPreset] = useState<PresetKey>('blank');
  const [date, setDate] = useState(todayISO);
  const [reference, setReference] = useState(() => initialDraft?.reference || '');
  const [narration, setNarration] = useState(() => initialDraft?.narration || '');
  const [lines, setLines] = useState<DraftLine[]>(() => linesFromRecord(initialDraft));
  const [files, setFiles] = useState<File[]>([]);
  const uploadedIds = useRef<{ key: string; ids: string[] }>({ key: '', ids: [] });
  const [saving, setSaving] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [lastSaved, setLastSaved] = useState<JournalRecord | null>(null);

  const { data: masters } = useQuery<MastersData>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get<MastersData>('/masters', { params: { company } })).data,
    enabled: Boolean(company),
    staleTime: 60000,
    retry: false,
  });

  const excludedLedgers = useMemo(() => {
    const blocked = new Set<string>();
    for (const name of [
      ...(masters?.bank_ledgers || []),
      ...(masters?.banks || []),
      ...(masters?.cash_ledgers || []),
      ...(masters?.vendors || []),
      ...(masters?.customers || []),
    ]) {
      if (name) blocked.add(name.trim().toLowerCase());
    }
    for (const [name, grp] of Object.entries(masters?.ledger_groups || {})) {
      if (grp && BLOCKED_ENTRY_GROUPS.has(grp.toLowerCase())) {
        blocked.add(name.trim().toLowerCase());
      }
    }
    return blocked;
  }, [masters]);

  const resolvedLines: ResolvedDraftLine[] = useMemo(() => {
    const moneyLedgers = new Set(
      [...(masters?.bank_ledgers || []), ...(masters?.banks || []), ...(masters?.cash_ledgers || [])]
        .map((n) => n.trim().toLowerCase())
        .filter(Boolean),
    );
    const vendorLedgers = new Set((masters?.vendors || []).map((n) => n.trim().toLowerCase()).filter(Boolean));
    const customerLedgers = new Set((masters?.customers || []).map((n) => n.trim().toLowerCase()).filter(Boolean));

    return lines.map((line) => {
      const paise = toPaise(line.amount);
      const key = line.ledger.trim().toLowerCase();
      const existingBlocked = groupFor(masters?.ledger_groups, line.ledger);
      const existingBlockedGroup =
        existingBlocked && BLOCKED_ENTRY_GROUPS.has(existingBlocked.toLowerCase()) ? existingBlocked : '';

      const fallbackGroup =
        line.group ||
        groupFor(masters?.ledger_groups, line.ledger) ||
        masterGroupOf(line.ledger) ||
        (line.side === 'Dr' ? 'Indirect Expenses' : 'Current Liabilities');

      const groupState = resolveEntryGroupState({
        ledger: line.ledger,
        group: line.groupDirty ? line.group : fallbackGroup,
        allLedgers: masters?.all_ledgers,
        ledgerGroups: masters?.ledger_groups,
        entryGroups: masters?.entry_groups,
        allGroups: masters?.groups,
        excludedLedgers,
      });

      let lineError = '';
      if (existingBlockedGroup) {
        lineError = `'${line.ledger.trim()}' belongs to ${existingBlockedGroup}. Use Payment (F5), Receipt (F6), or Bank Reconciliation instead.`;
      } else if (key && moneyLedgers.has(key)) {
        lineError = `'${line.ledger.trim()}' is a Bank or Cash account. Use Payment (F5), Receipt (F6), or Bank Reconciliation instead.`;
      } else if (key && vendorLedgers.has(key)) {
        lineError = `'${line.ledger.trim()}' is a Supplier. Use Add Bill (F9) or Pay Bill (F5) instead.`;
      } else if (key && customerLedgers.has(key)) {
        lineError = `'${line.ledger.trim()}' is a Customer. Use Add Invoice (F8) or Receive Payment (F6) instead.`;
      } else if (groupState.blockedGroup) {
        lineError = `'${groupState.finalGroup}' cannot be used in Journal. Pick an adjustment group like Indirect Expenses or Fixed Assets.`;
      } else if (groupState.isNew && !groupState.finalGroup) {
        lineError = `Pick a Tally Group for new ledger '${groupState.name}'.`;
      } else if (line.amount.trim() !== '' && paise <= 0) {
        lineError = 'Amount must be greater than ₹0.00.';
      }

      return { line, paise, groupState, existingBlockedGroup: existingBlockedGroup || (key && excludedLedgers.has(key) ? 'blocked' : ''), lineError };
    });
  }, [lines, masters, excludedLedgers]);

  const totals = useMemo(() => {
    let drPaise = 0;
    let crPaise = 0;
    const drLedgers = new Set<string>();
    const crLedgers = new Set<string>();
    const overlapNames: string[] = [];

    for (const item of resolvedLines) {
      const key = item.line.ledger.trim().toLowerCase();
      if (item.line.side === 'Dr') {
        drPaise += item.paise;
        if (key) drLedgers.add(key);
      } else {
        crPaise += item.paise;
        if (key) crLedgers.add(key);
      }
    }
    for (const item of resolvedLines) {
      const trimmed = item.line.ledger.trim();
      const key = trimmed.toLowerCase();
      if (key && drLedgers.has(key) && crLedgers.has(key) && !overlapNames.some((n) => sameMasterName(n, trimmed))) {
        overlapNames.push(trimmed);
      }
    }
    return {
      drPaise,
      crPaise,
      diffPaise: drPaise - crPaise,
      overlapNames,
      balanced: drPaise > 0 && drPaise === crPaise,
    };
  }, [resolvedLines]);

  const hasLineError = resolvedLines.some((r) => Boolean(r.lineError));
  const hasCompleteLines =
    resolvedLines.some((r) => r.line.side === 'Dr') &&
    resolvedLines.some((r) => r.line.side === 'Cr') &&
    resolvedLines.every((r) => Boolean(r.line.ledger.trim()) && r.paise > 0);

  const narrationClean = narration.trim().replace(/\s+/g, ' ');
  const canSubmit =
    tallyOnline === true &&
    !saving &&
    Boolean(date) &&
    narrationClean.length >= 2 &&
    hasCompleteLines &&
    !hasLineError &&
    totals.overlapNames.length === 0 &&
    totals.balanced;

  const missingHint = useMemo(() => {
    if (tallyOnline !== true || canSubmit) return '';
    if (!date) return 'Pick a voucher date.';
    if (hasLineError) return 'Fix the highlighted line above.';
    if (totals.overlapNames.length > 0) return 'Same ledger cannot be on both Dr and Cr.';
    if (!hasCompleteLines) return 'Pick ledgers and positive amounts on every Dr/Cr row.';
    if (!totals.balanced) return 'Debit and Credit totals must balance.';
    if (narrationClean.length < 2) return 'Enter a Narration (at least 2 characters) to enable posting.';
    return '';
  }, [tallyOnline, canSubmit, date, hasLineError, totals, hasCompleteLines, narrationClean]);

  const applyPreset = (key: PresetKey) => {
    setPreset(key);
    setSubmitError('');
    if (key === 'blank') {
      setLines(initialLines());
      setNarration('');
      return;
    }
    if (key === 'depreciation') {
      const existingAsset = masters?.fixed_assets?.[0] || 'Furniture & Fixtures';
      const assetGroup = groupFor(masters?.ledger_groups, existingAsset) || 'Fixed Assets';
      setLines([
        makeLine(nextRowId(), 'Dr', 'Depreciation', 'Indirect Expenses'),
        makeLine(nextRowId(), 'Cr', existingAsset, assetGroup),
      ]);
      setNarration('Being depreciation provided for the period');
      return;
    }
    if (key === 'accrual') {
      setLines([
        makeLine(nextRowId(), 'Dr', 'Audit Fees', 'Indirect Expenses'),
        makeLine(nextRowId(), 'Cr', 'Audit Fee Payable', 'Current Liabilities'),
      ]);
      setNarration('Being accrued expense provision created');
      return;
    }
    setLines([
      makeLine(nextRowId(), 'Dr', 'Office Expenses', 'Indirect Expenses'),
      makeLine(nextRowId(), 'Cr', 'Printing & Stationery', 'Indirect Expenses'),
    ]);
    setNarration('Being ledger adjustment transfer');
  };

  const updateLine = (id: string, patch: Partial<DraftLine>) => {
    setSubmitError('');
    setLines((prev) => prev.map((l) => (l.id === id ? { ...l, ...patch } : l)));
  };

  const pickLedger = (id: string, value: string) => {
    const trimmed = value.trim();
    if (!trimmed) {
      updateLine(id, { ledger: value, group: '', groupDirty: false, newParent: '' });
      return;
    }
    const tallyGroup = groupFor(masters?.ledger_groups, trimmed);
    const usualGroup = masterGroupOf(trimmed);
    const detected = tallyGroup || usualGroup;
    updateLine(id, {
      ledger: value,
      ...(detected ? { group: detected, groupDirty: true, newParent: '' } : {}),
    });
  };

  const pickGroup = (id: string, newGroup: string) => {
    setLines((prev) =>
      prev.map((l) => {
        if (l.id !== id) return l;
        const inTally = l.ledger.trim() ? groupFor(masters?.ledger_groups, l.ledger) : '';
        const shouldClearLedger = Boolean(inTally && newGroup.trim() && !sameMasterName(inTally, newGroup));
        return {
          ...l,
          group: newGroup,
          groupDirty: true,
          ...(shouldClearLedger ? { ledger: '' } : {}),
        };
      }),
    );
  };

  const addLine = (side: Side) => {
    setSubmitError('');
    setLines((prev) => [...prev, makeLine(nextRowId(), side)]);
  };

  const removeLine = (id: string) => {
    setSubmitError('');
    setLines((prev) => (prev.length > 2 ? prev.filter((l) => l.id !== id) : prev));
  };

  const missingForSide = (side: Side, currentPaise: number): number => {
    if (currentPaise > 0) return 0;
    if (side === 'Cr' && totals.diffPaise > 0) return totals.diffPaise;
    if (side === 'Dr' && totals.diffPaise < 0) return -totals.diffPaise;
    return 0;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    setSaving(true);
    setSubmitError('');
    try {
      let attachmentIds: string[] = [];
      if (files.length > 0) {
        const key = `${company}|${files.map((f) => `${f.name}:${f.size}:${f.lastModified}`).join('|')}`;
        if (uploadedIds.current.key === key) {
          attachmentIds = uploadedIds.current.ids;
        } else {
          attachmentIds = await uploadFiles(company, files);
          uploadedIds.current = { key, ids: attachmentIds };
        }
      }

      const payloadLines = resolvedLines.map(({ line, groupState }) => {
        const defaultParent = line.side === 'Dr' ? 'Indirect Expenses' : 'Current Liabilities';
        return {
          side: line.side,
          ledger: line.ledger.trim(),
          amount: Number(toPaise(line.amount) / 100),
          ...(groupState.isNew && groupState.finalGroup
            ? {
                new_group: groupState.finalGroup,
                ...(groupState.making ? { new_group_parent: line.newParent || defaultParent } : {}),
              }
            : {}),
        };
      });

      const res = await api.post<JournalRecord & { message?: string }>('/journals', {
        company,
        date,
        reference: reference.trim(),
        narration: narration.trim(),
        lines: payloadLines,
        attachment_ids: attachmentIds,
      });

      const created = res.data;
      setLastSaved(created);
      success(created.message || `Journal saved in ${company} (${formatINR(created.total)}).`);

      // Reset form cleanly for next entry while keeping selected date
      setPreset('blank');
      setReference('');
      setNarration('');
      setLines(initialLines());
      setFiles([]);
      uploadedIds.current = { key: '', ids: [] };

      qc.invalidateQueries({ queryKey: ['journals', company] });
      qc.invalidateQueries({ queryKey: ['masters', company] });
      qc.invalidateQueries({ queryKey: ['profit-loss'] });
      qc.invalidateQueries({ queryKey: ['pl-vouchers'] });
    } catch (err) {
      const msg = apiError(err, 'Tally did not accept this Journal voucher.');
      setSubmitError(msg);
      toastError(msg);
    } finally {
      setSaving(false);
    }
  };

  const newLedgers = resolvedLines.filter((r) => r.groupState.isNew && !r.existingBlockedGroup);
  const touchesPL = resolvedLines.some((r) =>
    PL_AFFECTING_GROUPS.has((r.groupState.effectiveGroup || '').toLowerCase()),
  );

  return (
    <div className="space-y-3">
      {lastSaved && (
        <div
          data-testid="journal-saved-banner"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-success/40 bg-success/10 px-4 py-2.5 text-xs text-text"
          role="status"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-success shrink-0" />
            <span>
              Posted <strong>{formatINR(lastSaved.total)}</strong> in {lastSaved.company} (MasterID{' '}
              <span className="font-mono font-bold">{lastSaved.master_id}</span>).
            </span>
          </div>
          <div className="flex items-center gap-3">
            <Link to="/profit-loss" className="font-bold text-primary hover:underline">
              Check Profit &amp; Loss
            </Link>
            <button type="button" onClick={onOpenRecent} className="font-bold text-primary hover:underline">
              View Recent Journals
            </button>
            <button
              type="button"
              onClick={() => setLastSaved(null)}
              aria-label="Dismiss saved notice"
              className="text-text-muted hover:text-text"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 w-full items-start xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <form
          onSubmit={handleSubmit}
          noValidate
          className="bg-surface border border-border rounded-xl shadow-xs p-4 space-y-3.5 min-w-0"
        >
          {/* Presets Bar */}
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Quick journal presets">
            <span className="text-2xs uppercase tracking-wider font-bold text-text-muted mr-1">Presets:</span>
            {(
              [
                ['blank', 'Blank'],
                ['depreciation', 'Depreciation'],
                ['accrual', 'Expense Accrual'],
                ['transfer', 'Ledger Transfer'],
              ] as [PresetKey, string][]
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                aria-pressed={preset === k}
                onClick={() => applyPreset(k)}
                className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition ${
                  preset === k
                    ? 'bg-primary text-white border-primary'
                    : 'bg-background border-border text-text-muted hover:text-text'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Date & Reference */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="journal-date" className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                Voucher Date <span className="text-error">*</span>
              </label>
              <input
                id="journal-date"
                aria-label="Voucher Date"
                type="date"
                required
                value={date}
                onChange={(e) => {
                  setDate(e.target.value);
                  setSubmitError('');
                }}
                className={inputClass}
              />
            </div>
            <div>
              <label htmlFor="journal-ref" className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                Reference / Working Paper #
              </label>
              <input
                id="journal-ref"
                aria-label="Reference"
                type="text"
                maxLength={80}
                value={reference}
                onChange={(e) => setReference(e.target.value)}
                placeholder="Optional (e.g. JV-DEP-NOV)"
                className={inputClass}
              />
            </div>
          </div>

          {/* Dr / Cr Lines */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-2xs uppercase tracking-wider text-text-muted font-bold">
                Journal Lines (Debit = Credit) <span className="text-error">*</span>
              </span>
              <span className="text-2xs text-text-muted">Only non-cash / non-bank / non-party ledgers</span>
            </div>

            <div className="space-y-2" data-testid="journal-lines">
              {resolvedLines.map((item, idx) => {
                const { line, paise, groupState, lineError } = item;
                const fillMissing = missingForSide(line.side, paise);
                const defaultParent = line.side === 'Dr' ? 'Indirect Expenses' : 'Current Liabilities';
                const rowParent = line.newParent || defaultParent;

                return (
                  <div
                    key={line.id}
                    data-testid={`journal-line-${idx}`}
                    className={`rounded-lg border p-2.5 space-y-2 transition ${
                      lineError ? 'border-error/60 bg-error/5' : 'border-border bg-surface-raised/60'
                    }`}
                  >
                    <div className="grid grid-cols-1 sm:grid-cols-[88px_minmax(0,1fr)_140px_34px] gap-2 items-center">
                      <select
                        aria-label={`Line ${idx + 1} side`}
                        value={line.side}
                        onChange={(e) => updateLine(line.id, { side: e.target.value as Side })}
                        className={`bg-background border border-border rounded-lg px-2 py-2 text-xs font-extrabold cursor-pointer focus:outline-none focus:border-primary ${
                          line.side === 'Dr' ? 'text-primary' : 'text-info'
                        }`}
                      >
                        <option value="Dr">Dr</option>
                        <option value="Cr">Cr</option>
                      </select>

                      <TypeOrPick
                        aria-label={`Line ${idx + 1} ledger`}
                        value={line.ledger}
                        onChange={(v) => pickLedger(line.id, v)}
                        options={groupState.offered}
                        placeholder={
                          line.side === 'Dr'
                            ? 'Pick or type Debit ledger (e.g. Depreciation)'
                            : 'Pick or type Credit ledger (e.g. Furniture & Fixtures)'
                        }
                        className={inputClass}
                      />

                      <div className="relative">
                        <input
                          aria-label={`Line ${idx + 1} amount`}
                          type="number"
                          step="0.01"
                          min="0.01"
                          value={line.amount}
                          onChange={(e) => updateLine(line.id, { amount: e.target.value })}
                          placeholder="0.00"
                          className={`${inputClass} font-mono font-bold text-right`}
                        />
                        {fillMissing > 0 && (
                          <button
                            type="button"
                            data-testid={`fill-balance-${idx}`}
                            onClick={() => updateLine(line.id, { amount: paiseToInput(fillMissing) })}
                            className="mt-1 w-full text-center text-3xs font-bold text-primary hover:underline"
                          >
                            Balance {formatINR(fillMissing / 100)}
                          </button>
                        )}
                      </div>

                      <button
                        type="button"
                        onClick={() => removeLine(line.id)}
                        disabled={lines.length <= 2}
                        aria-label={`Remove line ${idx + 1}`}
                        className="p-2 rounded-lg text-text-muted hover:text-error disabled:opacity-30 justify-self-end sm:justify-self-auto"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>

                    {/* New ledger group selector & parent */}
                    {groupState.isNew && !item.existingBlockedGroup && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1 border-t border-border/60 text-xs">
                        <div>
                          <label className="block text-3xs uppercase font-bold text-primary mb-1">
                            New ledger Tally Group *
                          </label>
                          <TypeOrPick
                            aria-label={`Line ${idx + 1} tally group`}
                            value={groupState.finalGroup}
                            onChange={(v) => pickGroup(line.id, v)}
                            options={groupState.groups}
                            placeholder="Pick or type Tally Group"
                            className={inputClass}
                          />
                        </div>
                        {groupState.making ? (
                          <div>
                            <label className="block text-3xs uppercase font-bold text-primary mb-1">
                              New group goes under
                            </label>
                            <select
                              aria-label={`Line ${idx + 1} parent group`}
                              value={rowParent}
                              onChange={(e) => updateLine(line.id, { newParent: e.target.value })}
                              className={inputClass}
                            >
                              {MASTER_GROUPS.map((g) => (
                                <option key={g} value={g}>
                                  {g}
                                </option>
                              ))}
                            </select>
                          </div>
                        ) : (
                          groupState.finalGroup && (
                            <p className="text-2xs text-primary font-medium self-end pb-1">
                              Creates &ldquo;{groupState.name}&rdquo; in Tally under {groupState.finalGroup}.
                            </p>
                          )
                        )}
                      </div>
                    )}

                    {/* Blocked / missing group message */}
                    {lineError && (
                      <p className="text-2xs text-error flex items-center gap-1 font-medium" role="alert">
                        <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                        <span>{lineError}</span>
                      </p>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => addLine('Dr')}
                className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-bold text-primary bg-primary/10 hover:bg-primary/20 border border-primary/30 rounded-lg transition"
              >
                <Plus className="w-3.5 h-3.5" /> Add Dr line
              </button>
              <button
                type="button"
                onClick={() => addLine('Cr')}
                className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-bold text-info bg-info/10 hover:bg-info/20 border border-info/30 rounded-lg transition"
              >
                <Plus className="w-3.5 h-3.5" /> Add Cr line
              </button>
            </div>
          </div>

          {/* Live Dr/Cr Balance Footer */}
          <div
            data-testid="balance-status"
            className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
              totals.balanced
                ? 'border-success/40 bg-success/10 text-success'
                : 'border-warn/40 bg-warn/10 text-text'
            }`}
          >
            <div className="flex flex-wrap items-center gap-4 font-mono font-bold">
              <span>Dr: {formatINR(totals.drPaise / 100)}</span>
              <span>Cr: {formatINR(totals.crPaise / 100)}</span>
            </div>
            <div className="font-bold">
              {totals.balanced ? (
                <span className="flex items-center gap-1">
                  <CheckCircle2 className="w-4 h-4" /> Balanced
                </span>
              ) : totals.drPaise === 0 && totals.crPaise === 0 ? (
                <span className="text-text-muted font-medium">Enter Debit and Credit amounts</span>
              ) : totals.diffPaise > 0 ? (
                <span className="text-warn">
                  Out by {formatINR(totals.diffPaise / 100)} (need {formatINR(totals.diffPaise / 100)} more on Cr)
                </span>
              ) : (
                <span className="text-warn">
                  Out by {formatINR(-totals.diffPaise / 100)} (need {formatINR(-totals.diffPaise / 100)} more on Dr)
                </span>
              )}
            </div>
          </div>

          {totals.overlapNames.length > 0 && (
            <div className="rounded-lg border border-error/40 bg-error/10 px-3 py-2 text-xs text-error flex items-center gap-2" role="alert">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>Cannot Debit and Credit the same ledger ({totals.overlapNames.join(', ')}) in one Journal.</span>
            </div>
          )}

          {/* Narration */}
          <div>
            <label htmlFor="journal-narration" className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
              Narration <span className="text-error">*</span>
            </label>
            <textarea
              id="journal-narration"
              aria-label="Narration"
              rows={2}
              required
              value={narration}
              onChange={(e) => {
                setNarration(e.target.value);
                setSubmitError('');
              }}
              placeholder="Explain the adjustment clearly for audit trail (e.g. Monthly depreciation @ 40%)"
              className={inputClass}
            />
          </div>

          {/* Supporting Working Paper Attachment */}
          <AttachmentPicker
            label="Working paper / calculation sheet (optional)"
            hint="PDF, JPG or PNG attached to this Journal entry"
            files={files}
            onChange={setFiles}
            disabled={saving}
          />

          {submitError && (
            <div className="rounded-lg border border-error/40 bg-error/10 px-3 py-2 text-xs text-error flex items-center gap-2" role="alert">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{submitError}</span>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-end gap-3 pt-1">
            {missingHint && (
              <span className="text-2xs text-text-muted" data-testid="missing-hint">
                {missingHint}
              </span>
            )}
            <button
              type="submit"
              disabled={!canSubmit}
              className="flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-bold bg-primary text-white hover:bg-primary/90 disabled:opacity-50 transition cursor-pointer disabled:cursor-not-allowed"
            >
              <Send className="w-4 h-4" />
              <span>{saving ? 'Posting to Tally...' : 'Post Journal to Tally (F7)'}</span>
            </button>
          </div>
        </form>

        {/* Right Column: Live Tally F7 Preview */}
        <aside className="bg-surface border border-border rounded-xl shadow-xs p-4 space-y-3 xl:sticky xl:top-4">
          <div className="flex items-center justify-between gap-2 pb-2 border-b border-border">
            <div className="flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-primary" />
              <span className="text-xs font-extrabold tracking-wider uppercase text-text">Preview &middot; Journal F7</span>
            </div>
            <span
              className={`px-2 py-0.5 rounded-full text-3xs font-bold ${
                totals.balanced ? 'bg-success/15 text-success' : 'bg-surface-raised text-text-muted'
              }`}
            >
              {totals.balanced ? 'Ready for Tally' : 'Draft'}
            </span>
          </div>

          <div className="bg-surface-raised rounded-lg p-3 border border-border space-y-2 text-xs">
            <div className="flex justify-between gap-2">
              <span className="text-text-muted">Company</span>
              <span className="font-bold text-text text-right">{company}</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-text-muted">Voucher Type</span>
              <span className="font-bold text-primary">Journal (F7)</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-text-muted">Voucher Date</span>
              <span className="font-semibold text-text">{date ? formatDisplayDate(date) : '—'}</span>
            </div>
            {reference.trim() && (
              <div className="flex justify-between gap-2">
                <span className="text-text-muted">Reference</span>
                <span className="font-mono font-bold text-text">{reference.trim()}</span>
              </div>
            )}

            <div className="border-t border-border pt-2 space-y-1.5" data-testid="preview-entries">
              <div className="text-3xs uppercase tracking-wider font-bold text-text-muted">Entries made in Tally</div>
              {resolvedLines.map((item) => (
                <div key={item.line.id} className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span
                      className={`text-2xs font-bold px-1 rounded ${
                        item.line.side === 'Dr' ? 'text-primary bg-primary/10' : 'text-info bg-info/10'
                      }`}
                    >
                      {item.line.side}
                    </span>
                    <span className="truncate font-medium text-text">{item.line.ledger.trim() || 'Select ledger'}</span>
                    <GroupTag group={item.groupState.effectiveGroup} />
                  </div>
                  <span className="font-mono font-bold text-text shrink-0">{formatINR(item.paise / 100)}</span>
                </div>
              ))}
            </div>

            <div className="border-t border-border pt-2 flex justify-between font-mono font-bold text-xs">
              <span>Total Dr {formatINR(totals.drPaise / 100)}</span>
              <span>Total Cr {formatINR(totals.crPaise / 100)}</span>
            </div>

            {narration.trim() && (
              <div className="border-t border-border pt-2 text-2xs text-text-muted">
                <span className="font-bold text-text">Narration:</span> {narration.trim()}
              </div>
            )}
          </div>

          <div className="rounded-lg bg-primary/5 border border-primary/20 p-3 space-y-1 text-2xs text-text-muted">
            <div className="font-bold text-text">CA Audit &amp; Report Impact</div>
            <p>
              {touchesPL
                ? 'Affects Profit & Loss (Expense / Income group touched) and immediately refreshes Profit & Loss on post.'
                : 'Adjusts ledger balances directly without touching Cash/Bank or Profit & Loss reports.'}
            </p>
            {newLedgers.length > 0 && (
              <p className="text-primary font-semibold">
                Auto-creates in Tally:{' '}
                {newLedgers.map((r) => `${r.groupState.name} (${r.groupState.finalGroup || 'select group'})`).join(', ')}
              </p>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
};

interface DrawerProps {
  company: string;
  tallyOnline: boolean | undefined;
  items: JournalRecord[];
  onCopy: (item: JournalRecord) => void;
  onClose: () => void;
}

const RecentJournalsDrawer: React.FC<DrawerProps> = ({ company, tallyOnline, items, onCopy, onClose }) => {
  const { isAdmin, user } = useAuth();
  const { success, error: toastError } = useToast();
  const qc = useQueryClient();
  const [undoTarget, setUndoTarget] = useState<JournalRecord | null>(null);
  const [undoBusy, setUndoBusy] = useState(false);
  const [undoError, setUndoError] = useState('');

  const canUndoItem = (item: JournalRecord) => isAdmin() || user?.username === item.created_by;

  const confirmUndo = async (reason: string) => {
    if (!undoTarget) return;
    setUndoBusy(true);
    setUndoError('');
    try {
      const res = await api.delete<{ message?: string }>(`/journals/${encodeURIComponent(undoTarget.id)}`, {
        data: { company, reason },
      });
      success(res.data?.message || `Journal removed from ${company}.`);
      setUndoTarget(null);
      qc.invalidateQueries({ queryKey: ['journals', company] });
      qc.invalidateQueries({ queryKey: ['masters', company] });
      qc.invalidateQueries({ queryKey: ['profit-loss'] });
      qc.invalidateQueries({ queryKey: ['pl-vouchers'] });
    } catch (err) {
      const msg = apiError(err, 'Could not delete this Journal voucher in Tally.');
      setUndoError(msg);
      toastError(msg);
    } finally {
      setUndoBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/50"
      role="dialog"
      aria-modal="true"
      aria-label="Recent Journals"
    >
      <div className="w-full max-w-lg bg-surface border-l border-border h-full flex flex-col shadow-2xl">
        <div className="flex items-center justify-between px-4 py-3 border-b border-border">
          <div className="flex items-center gap-2">
            <History className="w-4 h-4 text-primary" />
            <h3 className="text-sm font-bold text-text">Recent Journals &middot; {company}</h3>
          </div>
          <button
            type="button"
            data-dialog-close
            onClick={onClose}
            aria-label="Close"
            className="p-1 text-text-muted hover:text-text"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {items.length === 0 ? (
            <p className="text-xs text-text-muted">No Journals posted in TallyFlow for {company} yet.</p>
          ) : (
            items.map((item) => (
              <div
                key={item.id}
                data-testid={`recent-journal-${item.id}`}
                className={`rounded-lg border p-3 space-y-2 text-xs ${
                  item.undone ? 'border-border bg-surface-raised/40 opacity-70' : 'border-border bg-surface-raised'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-bold text-text">
                      {formatDisplayDate(item.date)} &middot;{' '}
                      <span className={item.undone ? 'line-through' : ''}>{formatINR(item.total)}</span>
                    </div>
                    <div className="text-3xs text-text-muted">
                      {item.reference ? `${item.reference} · ` : ''}MasterID {item.master_id} &middot; by {item.created_by}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => onCopy(item)}
                      title="Copy these Dr/Cr lines into the form to repeat next period"
                      aria-label={`Copy journal ${item.id} to form`}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded border border-border text-text-muted hover:text-text hover:bg-surface font-semibold text-2xs"
                    >
                      <Copy className="w-3 h-3" /> Copy
                    </button>
                    {item.undone ? (
                      <span className="px-2 py-0.5 rounded bg-border text-text-muted text-3xs font-bold">
                        Undone by {item.undone_by || 'user'}
                      </span>
                    ) : (
                      <button
                        type="button"
                        disabled={tallyOnline === false || !canUndoItem(item)}
                        onClick={() => {
                          setUndoError('');
                          setUndoTarget(item);
                        }}
                        title={
                          tallyOnline === false
                            ? 'Start Tally Prime to undo'
                            : !canUndoItem(item)
                              ? `Only an admin or ${item.created_by} can delete this Journal`
                              : 'Delete this Journal in Tally'
                        }
                        aria-label={`Undo journal ${item.id}`}
                        className="px-2.5 py-1 rounded border border-error/40 text-error hover:bg-error/10 font-bold text-2xs disabled:opacity-40"
                      >
                        Undo / Delete
                      </button>
                    )}
                  </div>
                </div>

                <div className="space-y-0.5 border-t border-border/60 pt-1.5">
                  {item.dr.map((d, i) => (
                    <div key={`dr-${i}`} className="flex justify-between">
                      <span>
                        <strong className="text-primary">Dr</strong> {d.ledger}
                      </span>
                      <span className="font-mono">{formatINR(d.amount)}</span>
                    </div>
                  ))}
                  {item.cr.map((c, i) => (
                    <div key={`cr-${i}`} className="flex justify-between">
                      <span>
                        <strong className="text-info">Cr</strong> {c.ledger}
                      </span>
                      <span className="font-mono">{formatINR(c.amount)}</span>
                    </div>
                  ))}
                </div>

                <p className="text-2xs text-text-muted">{item.narration}</p>

                {(item.attachments?.length || 0) > 0 && (
                  <div className="flex items-center gap-1.5 text-3xs text-primary font-semibold">
                    <AttachmentButton
                      count={item.attachments.length}
                      allowAdd={!item.undone && canUndoItem(item)}
                      target={
                        item.undone
                          ? { company, ids: item.attachments, title: `Files for Journal ${item.reference || item.master_id}` }
                          : {
                              company,
                              ref: `JRN-${item.master_id || item.id}`,
                              kind: 'journal',
                              vendor: 'Journal',
                              title: `Files for Journal ${item.reference || item.master_id}`,
                            }
                      }
                    />
                    <span>{item.attachments.length} supporting file(s)</span>
                  </div>
                )}

                {item.undone && item.undo_reason && (
                  <p className="text-3xs text-text-muted italic">Reason: {item.undo_reason}</p>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      {undoTarget && (
        <ConfirmDeleteModal
          title="Undo Journal in Tally?"
          confirmLabel="Delete from Tally"
          busy={undoBusy}
          error={undoError}
          onConfirm={confirmUndo}
          onClose={() => setUndoTarget(null)}
        >
          <p>
            This permanently deletes the Journal voucher for <strong>{formatINR(undoTarget.total)}</strong> dated{' '}
            <strong>{formatDisplayDate(undoTarget.date)}</strong> (MasterID{' '}
            <span className="font-mono">{undoTarget.master_id}</span>) from <strong>{company}</strong> in Tally Prime.
          </p>
        </ConfirmDeleteModal>
      )}
    </div>
  );
};

export default JournalPage;
