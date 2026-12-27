import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAiJob } from '~/composables/useAiJob'

const { api } = vi.hoisted(() => ({ api: vi.fn() }))
vi.mock('~/composables/useApi', () => ({ useApi: () => ({ api }) }))
vi.mock('@nuxt/ui/composables/useToast', () => ({ useToast: () => ({ add: vi.fn() }) }))

const pdf = () => new File(['%PDF-'], 'a.pdf', { type: 'application/pdf' })

describe('useAiJob', () => {
  beforeEach(() => api.mockReset())

  it('deletes the previous job when another file is uploaded', async () => {
    api.mockResolvedValueOnce({ job_id: 'first' }).mockResolvedValue({ job_id: 'second' })
    const { job, create } = useAiJob()
    await create(pdf())
    await create(pdf())
    expect(api).toHaveBeenCalledWith('/api/v1/ai/jobs/first', { method: 'DELETE' })
    expect(job.value?.job_id).toBe('second')
  })

  it('forgets the previous job when the new upload fails', async () => {
    api.mockResolvedValueOnce({ job_id: 'first' }).mockResolvedValueOnce({}).mockRejectedValueOnce(new Error('boom'))
    const { job, create } = useAiJob()
    await create(pdf())
    await create(pdf())
    expect(job.value).toBeNull()
  })
})
