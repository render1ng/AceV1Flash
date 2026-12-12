//! Keep the executor and its descendants inside the service's Windows Job Object.
use anyhow::{Context, Result};
use std::{
    io,
    os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
    process::Child,
};
use windows_sys::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation,
    SetInformationJobObject, TerminateJobObject,
};

pub struct JobObject(OwnedHandle);

impl JobObject {
    pub fn attach(child: &Child) -> Result<Self> {
        // A null security descriptor makes this handle non-inheritable. The executor
        // waits for Rust's acknowledgement before starting any model worker.
        let raw = unsafe { CreateJobObjectW(std::ptr::null(), std::ptr::null()) };
        if raw.is_null() {
            return Err(io::Error::last_os_error()).context("Create executor job");
        }
        // SAFETY: CreateJobObjectW returned a new owned handle, released by OwnedHandle.
        let job = Self(unsafe { OwnedHandle::from_raw_handle(raw) });
        let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        let configured = unsafe {
            SetInformationJobObject(
                raw,
                JobObjectExtendedLimitInformation,
                (&limits as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
                std::mem::size_of_val(&limits) as u32,
            )
        };
        if configured == 0 {
            return Err(io::Error::last_os_error()).context("Configure executor job");
        }
        if unsafe { AssignProcessToJobObject(raw, child.as_raw_handle()) } == 0 {
            return Err(io::Error::last_os_error()).context("Assign executor to job");
        }
        Ok(job)
    }

    pub fn terminate(&self) {
        // The handle names only this service's model process tree.
        unsafe { TerminateJobObject(self.0.as_raw_handle(), 1) };
    }
}
