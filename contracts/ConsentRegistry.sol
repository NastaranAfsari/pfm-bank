// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// Consent registry for the PFM system.
/// Only the bank (the account that deployed the contract) can write records.
/// `subject` is the HMAC of the customer id, never the id itself.
contract ConsentRegistry {
    address public immutable bank;

    struct Record {
        bytes32 subject;
        bytes32 scope;
        bool granted;
        uint256 time;
    }

    Record[] private records;
    mapping(bytes32 => mapping(bytes32 => bool)) private consent;

    event ConsentChanged(bytes32 indexed subject, bytes32 indexed scope, bool granted, uint256 time);

    modifier onlyBank() {
        require(msg.sender == bank, "only bank");
        _;
    }

    constructor() {
        bank = msg.sender;
    }

    function grant(bytes32 subject, bytes32 scope) external onlyBank {
        _set(subject, scope, true);
    }

    function revoke(bytes32 subject, bytes32 scope) external onlyBank {
        _set(subject, scope, false);
    }

    function hasConsent(bytes32 subject, bytes32 scope) external view returns (bool) {
        return consent[subject][scope];
    }

    function recordCount() external view returns (uint256) {
        return records.length;
    }

    function getRecord(uint256 i) external view returns (bytes32, bytes32, bool, uint256) {
        Record storage r = records[i];
        return (r.subject, r.scope, r.granted, r.time);
    }

    function _set(bytes32 subject, bytes32 scope, bool granted) private {
        require(subject != bytes32(0), "empty subject");
        consent[subject][scope] = granted;
        records.push(Record(subject, scope, granted, block.timestamp));
        emit ConsentChanged(subject, scope, granted, block.timestamp);
    }
}
