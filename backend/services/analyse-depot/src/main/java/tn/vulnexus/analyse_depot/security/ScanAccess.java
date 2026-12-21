package tn.vulnexus.analyse_depot.security;

import tn.vulnexus.analyse_depot.entity.ScanEntity;

/** One place that decides who may see a scan. Use it everywhere a scan is read. */
public final class ScanAccess {
    public static final String READ_ALL = "scan:read-all";

    private ScanAccess() { }

    /** Owner, or anyone holding scan:read-all. Scans from before accounts existed (no owner) need scan:read-all. */
    public static boolean canRead(ScanEntity scan, CurrentUser user) {
        if (user.can(READ_ALL)) return true;
        return scan.getOwnerId() != null && scan.getOwnerId().equals(user.id());
    }
}
