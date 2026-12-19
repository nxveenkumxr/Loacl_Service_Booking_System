-- phpMyAdmin SQL Dump
-- version 2.11.6
-- http://www.phpmyadmin.net
--
-- Host: localhost
-- Generation Time: Feb 12, 2026 at 10:05 AM
-- Server version: 5.0.51
-- PHP Version: 5.2.6

SET SQL_MODE="NO_AUTO_VALUE_ON_ZERO";


/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8 */;

--
-- Database: `1homeservicedj`
--

-- --------------------------------------------------------

--
-- Table structure for table `booktb`
--

CREATE TABLE `booktb` (
  `id` bigint(10) NOT NULL auto_increment,
  `UserName` varchar(250) NOT NULL,
  `ServicerName` varchar(250) NOT NULL,
  `ServiceName` varchar(250) NOT NULL,
  `Date` varchar(250) NOT NULL,
  `address` varchar(500) NOT NULL,
  `Info` varchar(500) NOT NULL,
  `Status` varchar(250) NOT NULL,
  `Amount` varchar(50) NOT NULL,
  PRIMARY KEY  (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=latin1 AUTO_INCREMENT=1 ;

--
-- Dumping data for table `booktb`
--


-- --------------------------------------------------------

--
-- Table structure for table `employeetb`
--

CREATE TABLE `employeetb` (
  `id` bigint(10) NOT NULL auto_increment,
  `Name` varchar(250) NOT NULL,
  `Email` varchar(250) NOT NULL,
  `Mobile` varchar(250) NOT NULL,
  `Address` varchar(250) NOT NULL,
  `UserName` varchar(250) NOT NULL,
  `Password` varchar(250) NOT NULL,
  `ptype` varchar(250) NOT NULL,
  `Image` varchar(500) NOT NULL,
  `Date` varchar(250) NOT NULL,
  `Status` varchar(250) NOT NULL,
  PRIMARY KEY  (`id`)
) ENGINE=InnoDB  DEFAULT CHARSET=latin1 AUTO_INCREMENT=3 ;

--
-- Dumping data for table `employeetb`
--

INSERT INTO `employeetb` (`id`, `Name`, `Email`, `Mobile`, `Address`, `UserName`, `Password`, `ptype`, `Image`, `Date`, `Status`) VALUES
(1, 'jack', 'fantasypythonprojects@gmail.com', '9087254568', 'Trichy', 'jack', 'jack', 'Plumbing', 'static/profile/1028_logo1-removebg-preview.png', '2026-02-08', 'Active'),
(2, 'viswa', '9087254568', 'fantasypythonprojects@gmail.com', 'Trichy', 'viswa', 'viswa', 'Plumbing', 'static/profile/9944_12146015_Wavy_Gen-01_Single-10.png', '2026-02-12', 'Active');

-- --------------------------------------------------------

--
-- Table structure for table `feedtb`
--

CREATE TABLE `feedtb` (
  `id` bigint(10) NOT NULL auto_increment,
  `UserName` varchar(250) NOT NULL,
  `info` varchar(500) NOT NULL,
  PRIMARY KEY  (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=latin1 AUTO_INCREMENT=1 ;

--
-- Dumping data for table `feedtb`
--


-- --------------------------------------------------------

--
-- Table structure for table `regtb`
--

CREATE TABLE `regtb` (
  `id` bigint(10) NOT NULL auto_increment,
  `Name` varchar(250) NOT NULL,
  `Email` varchar(250) NOT NULL,
  `Mobile` varchar(250) NOT NULL,
  `Address` varchar(250) NOT NULL,
  `UserName` varchar(250) NOT NULL,
  `Password` varchar(250) NOT NULL,
  PRIMARY KEY  (`id`)
) ENGINE=InnoDB  DEFAULT CHARSET=latin1 AUTO_INCREMENT=3 ;

--
-- Dumping data for table `regtb`
--

INSERT INTO `regtb` (`id`, `Name`, `Email`, `Mobile`, `Address`, `UserName`, `Password`) VALUES
(1, 'mark', '9087254568', 'fantasypythonprojects@gmail.com', 'Trichy', 'mark', 'mark'),
(2, 'vishnu', '9087254568', 'fantasypythonprojects@gmail.com', 'Trichy', 'vishnu', 'vishnu');

-- --------------------------------------------------------

--
-- Table structure for table `reviewtb`
--

CREATE TABLE `reviewtb` (
  `id` bigint(250) NOT NULL auto_increment,
  `EmpId` varchar(250) NOT NULL,
  `Mobile` varchar(250) NOT NULL,
  `SType` varchar(250) NOT NULL,
  `EmptName` varchar(250) NOT NULL,
  `Image` varchar(500) NOT NULL,
  `UserName` varchar(250) NOT NULL,
  `Rate` int(250) NOT NULL,
  `Review` varchar(500) NOT NULL,
  `Smile1` int(250) NOT NULL,
  `Smile2` int(250) NOT NULL,
  `Smile3` int(250) NOT NULL,
  `Smile4` int(250) NOT NULL,
  `Smile5` int(250) NOT NULL,
  `Smile6` int(250) NOT NULL,
  `Result` varchar(250) NOT NULL,
  PRIMARY KEY  (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=latin1 AUTO_INCREMENT=1 ;

--
-- Dumping data for table `reviewtb`
--


-- --------------------------------------------------------

--
-- Table structure for table `servicetb`
--

CREATE TABLE `servicetb` (
  `id` bigint(10) NOT NULL auto_increment,
  `ServiceName` varchar(250) NOT NULL,
  `Info` varchar(500) NOT NULL,
  `Image` varchar(500) NOT NULL,
  PRIMARY KEY  (`id`)
) ENGINE=InnoDB  DEFAULT CHARSET=latin1 AUTO_INCREMENT=3 ;

--
-- Dumping data for table `servicetb`
--

INSERT INTO `servicetb` (`id`, `ServiceName`, `Info`, `Image`) VALUES
(1, 'Plumbing', 'Water Service', 'static/services/2895_178462-OWH94V-709.jpg'),
(2, 'Electrician', 'Electrician', 'static/services/7283_178462-OWH94V-709.jpg');

-- --------------------------------------------------------

--
-- Table structure for table `temptb`
--

CREATE TABLE `temptb` (
  `ProductId` varchar(250) NOT NULL,
  `CompanyName` varchar(250) NOT NULL,
  `ProductType` varchar(250) NOT NULL,
  `ProductName` varchar(250) NOT NULL,
  `Price` varchar(250) NOT NULL,
  `Image` varchar(250) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=latin1;

--
-- Dumping data for table `temptb`
--

