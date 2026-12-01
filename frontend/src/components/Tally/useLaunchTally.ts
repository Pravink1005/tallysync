import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '../../services/api';
import { useToast } from '../../context/ToastContext';
import { useTallyOnline } from '../Common/useCompanies';

/** The "Launch Tally" button: asks the server to start Tally Prime (only when that is safe), then watches until it answers. */
export function useLaunchTally() {
  const qc = useQueryClient();
  const { error, success } = useToast();
  const online = useTallyOnline();
  const [launching, setLaunching] = useState(false);
  const since = useRef(0);

  useEffect(() => {
    if (!launching) return;
    if (online) { setLaunching(false); success('Tally Prime is running', 'Open your company in Tally, then press Refresh companies.'); qc.invalidateQueries({ queryKey: ['companies'] }); return; }
    const t = setInterval(() => {
      if (Date.now() - since.current > 90000) { setLaunching(false); error('Tally Prime did not start', 'It is taking too long. Open Tally Prime yourself.'); return; }
      qc.invalidateQueries({ queryKey: ['health'] });
    }, 2000);
    return () => clearInterval(t);
  }, [launching, online]); // eslint-disable-line react-hooks/exhaustive-deps

  const launch = async () => {
    since.current = Date.now();
    setLaunching(true);
    try {
      const res = await api.post('/tally/launch');
      if (res.data?.online) setLaunching(false);
    } catch (e: any) {
      setLaunching(false);
      error('Could not start Tally Prime', e?.response?.data?.detail || 'Please open Tally Prime yourself.');
    }
  };
  return { launch, launching };
}
