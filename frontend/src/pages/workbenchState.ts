import { createContext, useContext, useEffect, useState } from 'react';
import { request } from './workbenchClient';

export const ProjectContext = createContext({ projectId: 1, token: '' });
export const useProject = () => useContext(ProjectContext);

type Result<T> = { data: T; error?: never } | { error: string; data?: never };

export function useResource<T>(path: string | null, revision = 0) {
  const { projectId } = useProject();
  const key = `${projectId}:${path}:${revision}`;
  const [result, setResult] = useState<{ key: string; result: Result<T> }>();
  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    request<T>(projectId, path, { signal: controller.signal }).then(
      (data) => { if (!controller.signal.aborted) setResult({ key, result: { data } }); },
      (error: unknown) => { if (!controller.signal.aborted) setResult({ key, result: { error: String(error) } }); },
    );
    return () => controller.abort();
  }, [key, path, projectId]);
  return result?.key === key ? result.result : undefined;
}

export function useAction() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  async function run(action: () => Promise<unknown>) {
    setError('');
    setPending(true);
    try { await action(); }
    catch (problem) { setError(problem instanceof Error ? problem.message : String(problem)); }
    finally { setPending(false); }
  }
  return { pending, error, run };
}
