import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { customer, messages } from '../services/customer'
import type { Chat, Turn, Lang } from '../types/customer'

type Update =
  | { path: 'messages'; body: Turn }
  | { path: 'language'; body: { demo: string; version: number; language: Lang } }
export function useChat() {
  const cache = useQueryClient()
  const queryKey = ['chat']
  const mutation = useMutation({
    mutationFn: async ({ path, body }: Update) => {
      try {
        return await customer<Chat>(path, body)
      } catch (error) {
        // A lost HTTP response can hide an already committed customer turn.
        if (path === 'messages') {
          const saved = await messages().catch(() => null)
          if (saved?.demo === body.demo && saved.messages.some((m) => m.client_id === body.client_id))
            return saved
        }
        throw error
      }
    },
    onMutate: () => cache.cancelQueries({ queryKey }),
    onSuccess: async (data) => {
      await cache.cancelQueries({ queryKey })
      cache.setQueryData(queryKey, data)
    },
    onError: () => cache.invalidateQueries({ queryKey }),
  })
  const query = useQuery({
    queryKey,
    queryFn: ({ signal }) => messages(signal),
    enabled: !mutation.isPending,
    refetchInterval: ({ state }) =>
      state.data?.ended || state.error?.message === 'expired' ? false : state.data?.human ? 6000 : 15000,
    staleTime: 4000,
    gcTime: 0,
    refetchIntervalInBackground: false,
  })
  return { query, mutation }
}
