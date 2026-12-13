'use client'

import { useEffect, useRef, useState } from 'react'
import { useParams, useRouter } from 'next/navigation'
import { useApplication } from '@/hooks/useApplications'
import { invalidateRunQueries } from '@/hooks/useAgentStatus'
import { useAuth } from '@/lib/auth'
import { isAssessmentInFlight } from '@/lib/utils'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { emailApi, loansApi } from '@/lib/api'
import { ApplicationDetail } from '@/components/applications/ApplicationDetail'
import { Skeleton } from '@/components/ui/skeleton'
import { GeneratedEmail } from '@/types'

export default function ApplicationDetailPage() {
  const params = useParams()
  const id = params.id as string
  const router = useRouter()
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false)
  const [isDeleting, setIsDeleting] = useState(false)
  const isAdmin = user?.role === 'admin'

  const { data: application, isLoading: appLoading, isError, error } = useApplication(id)

  // When the assessment finishes, fetch the email and workflow it produced
  // (the application itself was just re-fetched, so it is not invalidated).
  const status = application?.status
  const previousStatus = useRef(status)
  useEffect(() => {
    const before = previousStatus.current
    previousStatus.current = status
    if (before && status && isAssessmentInFlight(before) && !isAssessmentInFlight(status)) {
      queryClient.invalidateQueries({ queryKey: ['agentRun', id] })
      queryClient.invalidateQueries({ queryKey: ['email', id] })
    }
  }, [status, id, queryClient])

  const { data: email, isError: emailError, error: emailQueryError } = useQuery<GeneratedEmail>({
    queryKey: ['email', id],
    queryFn: async () => {
      const { data } = await emailApi.get(id)
      return data
    },
    enabled: !!id,
    retry: false,
  })

  const handleRefresh = () => invalidateRunQueries(queryClient, id)

  const handleDelete = async () => {
    setIsDeleting(true)
    try {
      await loansApi.delete(id)
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      router.push('/dashboard/applications')
    } catch (error) {
      console.error('Failed to delete application:', error)
      setIsDeleting(false)
      setShowDeleteConfirm(false)
    }
  }

  if (appLoading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-48 w-full" />
        <Skeleton className="h-48 w-full" />
      </div>
    )
  }

  if (isError) {
    return (
      <div className="flex h-64 flex-col items-center justify-center gap-3">
        <p className="font-medium text-destructive">Failed to load application</p>
        <p className="text-sm text-muted-foreground">
          {error instanceof Error ? error.message : 'An unexpected error occurred'}
        </p>
        <button
          className="mt-2 rounded-md border px-4 py-2 text-sm hover:bg-muted"
          onClick={() => router.back()}
        >
          Go Back
        </button>
      </div>
    )
  }

  if (!application) {
    return (
      <div className="flex h-64 items-center justify-center">
        <p className="text-muted-foreground">Application not found</p>
      </div>
    )
  }

  return (
    <>
      {emailError && (emailQueryError as any)?.response?.status !== 404 && (
        <p className="text-sm text-destructive mb-4">Failed to load email preview. Please refresh.</p>
      )}
      <ApplicationDetail
        application={application}
        email={email || null}
        onRefresh={handleRefresh}
        onDelete={isAdmin ? handleDelete : undefined}
        isDeleting={isDeleting}
        showDeleteConfirm={showDeleteConfirm}
        onDeleteConfirmToggle={setShowDeleteConfirm}
      />
    </>
  )
}
